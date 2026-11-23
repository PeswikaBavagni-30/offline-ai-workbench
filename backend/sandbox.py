"""Static safety checks and resource-limited execution for user/AI-written code.

Layers of defence:

1. ``check_security``: Python is parsed with ``ast`` and dangerous imports,
   calls, dunder access and dynamic-import tricks are rejected (comments and
   strings don't cause false positives; ``__import__("o" + "s")`` is caught).
   JavaScript and Java use regex rules, which are weaker.
2. ``run_process`` executes code in a throw-away directory with a minimal
   environment, its own process group and kernel resource limits (CPU time,
   file size, open files; for Python also memory and no forking).
3. Container mode (SANDBOX_URL): all of the above happens inside a separate,
   network-less runner container, ideally under gVisor (runtime: runsc).
   This is the recommended setup for anything other than personal use.

Process mode alone is NOT a security boundary equivalent to a container or VM.
"""

from __future__ import annotations

import ast
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass

try:  # Not available on Windows
    import resource
except ImportError:  # pragma: no cover - Windows only
    resource = None


BLOCKED_MODULES = {
    "ctypes": "Direct memory access via ctypes is restricted.",
    "cffi": "Native code loading is restricted.",
    "subprocess": "Subprocess execution is restricted in the code runner.",
    "multiprocessing": "Spawning processes is restricted in the code runner.",
    "pty": "Low-level terminal manipulation is restricted.",
    "termios": "Low-level terminal manipulation is restricted.",
    "fcntl": "Low-level I/O manipulation is restricted.",
    "resource": "Changing resource limits is restricted.",
    "signal": "Signal handling is restricted.",
    "socket": "Network access is prohibited during sandbox execution.",
    "ssl": "Network access is prohibited during sandbox execution.",
    "select": "Network access is prohibited during sandbox execution.",
    "selectors": "Network access is prohibited during sandbox execution.",
    "urllib": "Network access is prohibited during sandbox execution.",
    "http": "Network access is prohibited during sandbox execution.",
    "requests": "Network access is prohibited during sandbox execution.",
    "httpx": "Network access is prohibited during sandbox execution.",
    "aiohttp": "Network access is prohibited during sandbox execution.",
    "ftplib": "Network access is prohibited during sandbox execution.",
    "smtplib": "Network access is prohibited during sandbox execution.",
    "telnetlib": "Network access is prohibited during sandbox execution.",
    "xmlrpc": "Network access is prohibited during sandbox execution.",
    "webbrowser": "Opening external programs is restricted.",
    "importlib": "Dynamic imports are restricted.",
    "builtins": "Modifying builtins is restricted.",
    "code": "Nested interpreters are restricted.",
    "codeop": "Nested interpreters are restricted.",
    "marshal": "Loading raw bytecode is restricted.",
    "pickle": "Unpickling arbitrary data is restricted.",
    "shelve": "Unpickling arbitrary data is restricted.",
    "gc": "Inspecting interpreter internals is restricted.",
    "inspect": "Inspecting interpreter internals is restricted.",
    "sysconfig": "Inspecting interpreter internals is restricted.",
}

BLOCKED_CALLS = {
    "__import__": "Dynamic imports are restricted.",
    "eval": "eval() is restricted in the code runner.",
    "exec": "exec() is restricted in the code runner.",
    "compile": "compile() is restricted in the code runner.",
    "globals": "Access to interpreter globals is restricted.",
    "vars": "Access to interpreter internals is restricted.",
    "breakpoint": "Debugger hooks are restricted.",
}

# Attribute names that are dangerous whatever object they are accessed on.
BLOCKED_ATTRIBUTES = {
    "system", "popen", "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv",
    "spawnve", "spawnvp", "spawnvpe", "posix_spawn", "posix_spawnp",
    "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp",
    "execvpe", "fork", "forkpty", "kill", "killpg", "remove", "unlink",
    "rmdir", "removedirs", "rmtree", "chmod", "chown", "chroot", "environ",
    "environb", "getenv", "putenv", "unsetenv", "setuid", "setgid",
    "open_connection", "start_server", "create_subprocess_exec",
    "create_subprocess_shell", "modules", "settrace", "setprofile",
    "_getframe", "addaudithook",
}

SENSITIVE_PATH_FRAGMENTS = (
    "/var/run/docker.sock", ".docker", ".aws", ".ssh", "/etc/passwd",
    "/etc/shadow", "/proc/", "/root", "id_rsa", ".env",
)

# Dunder names that are safe and common in normal code.
ALLOWED_DUNDERS = {"__init__", "__name__", "__main__", "__doc__", "__str__",
                   "__repr__", "__eq__", "__lt__", "__le__", "__gt__",
                   "__ge__", "__hash__", "__len__", "__iter__", "__next__",
                   "__enter__", "__exit__", "__call__", "__getitem__",
                   "__setitem__", "__contains__", "__add__", "__sub__",
                   "__mul__", "__truediv__", "__post_init__", "__slots__",
                   "__file__", "__version__", "__all__", "__class__",
                   "__qualname__", "__module__"}


@dataclass
class SecurityFinding:
    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


class _SecurityVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.findings: list[SecurityFinding] = []

    def _flag(self, node: ast.AST, message: str) -> None:
        self.findings.append(SecurityFinding(getattr(node, "lineno", 0), message))

    def _check_module(self, node: ast.AST, module: str | None) -> None:
        if not module:
            return
        root = module.split(".")[0]
        if root in BLOCKED_MODULES:
            self._flag(node, f"import of '{module}': {BLOCKED_MODULES[root]}")

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._check_module(node, alias.name)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._check_module(node, node.module)
        if node.module and node.module.split(".")[0] in ("os", "shutil", "sys", "asyncio"):
            for alias in node.names:
                if alias.name in BLOCKED_ATTRIBUTES or alias.name == "*":
                    self._flag(node, f"'from {node.module} import {alias.name}' is restricted.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name):
            if func.id in BLOCKED_CALLS:
                self._flag(node, BLOCKED_CALLS[func.id])
            elif func.id in ("getattr", "setattr", "delattr", "hasattr") and len(node.args) >= 2:
                name_arg = node.args[1]
                if not (isinstance(name_arg, ast.Constant) and isinstance(name_arg.value, str)):
                    self._flag(node, f"{func.id}() with a computed attribute name is restricted.")
                elif name_arg.value in BLOCKED_ATTRIBUTES or name_arg.value.startswith("__"):
                    self._flag(node, f"{func.id}(..., '{name_arg.value}') is restricted.")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        attr = node.attr
        if attr in BLOCKED_ATTRIBUTES:
            self._flag(node, f"access to '.{attr}' is restricted.")
        elif attr.startswith("__") and attr.endswith("__") and attr not in ALLOWED_DUNDERS:
            self._flag(node, f"access to interpreter internals ('.{attr}') is restricted.")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in ("__builtins__", "__loader__", "__spec__"):
            self._flag(node, f"access to '{node.id}' is restricted.")
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str):
            lowered = node.value.lower()
            for fragment in SENSITIVE_PATH_FRAGMENTS:
                if fragment in lowered:
                    self._flag(node, "access to host credentials, sockets or system files is prohibited.")
                    break


_JS_BLOCKED_MODULES = (
    "child_process|cluster|worker_threads|net|http|https|http2|dgram|dns|tls|fs|fs/promises|"
    "vm|v8|inspector|os|process|module|repl|async_hooks|perf_hooks|wasi"
)

# Regex rules for JavaScript and Java. Weaker than Python's AST analysis, which
# is why the container sandbox (SANDBOX_URL) is recommended for these languages.
_PATTERN_RULES: dict[str, list[tuple[str, str]]] = {
    "javascript": [
        (rf"\brequire\s*\(\s*['\"](?:node:)?(?:{_JS_BLOCKED_MODULES})['\"]\s*\)",
            "requiring system modules (fs, child_process, net, …) is restricted."),
        (rf"\bfrom\s+['\"](?:node:)?(?:{_JS_BLOCKED_MODULES})['\"]",
            "importing system modules (fs, child_process, net, …) is restricted."),
        (r"\bimport\s*\(", "dynamic import() is restricted."),
        (r"\brequire\s*\(\s*[^'\"\s)]", "require() with a computed module name is restricted."),
        (r"\bprocess\s*\.\s*(?:env|binding|_linkedBinding|dlopen|kill|mainModule)\b",
            "access to process internals is restricted."),
        (r"\beval\s*\(|\bnew\s+Function\b|\bFunction\s*\(", "eval()/new Function() are restricted."),
        (r"\bconstructor\s*\.\s*constructor\b|\b__proto__\b", "prototype tricks are restricted."),
        (r"\b(?:fetch|WebSocket|XMLHttpRequest|EventSource)\b", "network access is prohibited."),
        (r"\b(?:globalThis|global)\s*\[", "dynamic global access is restricted."),
    ],
    "java": [
        (r"\bRuntime\s*\.\s*getRuntime\b|\bProcessBuilder\b|\bProcessHandle\b",
            "starting processes is restricted."),
        (r"\bjava\s*\.\s*net\b|\bjava\s*\.\s*nio\s*\.\s*channels\b|\bjavax\s*\.\s*net\b",
            "network access is prohibited."),
        (r"\bjava\s*\.\s*nio\s*\.\s*file\b|\bjava\s*\.\s*io\s*\.\s*(?:File\w*|RandomAccessFile)\b"
         r"|\bnew\s+(?:File|FileInputStream|FileOutputStream|FileReader|FileWriter|RandomAccessFile)\s*\(",
            "file-system access is restricted."),
        (r"\bSystem\s*\.\s*(?:getenv|getProperties|load|loadLibrary|setSecurityManager)\b",
            "access to the host environment is restricted."),
        (r"\bjava\s*\.\s*lang\s*\.\s*reflect\b|\.\s*setAccessible\s*\(|\bClass\s*\.\s*forName\b"
         r"|\bMethodHandles\b|\bsun\s*\.\s*misc\b|\bjdk\s*\.\s*internal\b",
            "reflection and JVM internals are restricted."),
        (r"\bjavax\s*\.\s*script\b|\bScriptEngine\b", "embedded script engines are restricted."),
    ],
}


def _strip_comments(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    return re.sub(r"(?m)(^|[^:\"'])//.*$", r"\1", code)


def _pattern_findings(code: str, language: str) -> list[SecurityFinding]:
    findings = []
    stripped = _strip_comments(code)
    for pattern, message in _PATTERN_RULES[language]:
        match = re.search(pattern, stripped)
        if match:
            line = stripped.count("\n", 0, match.start()) + 1
            findings.append(SecurityFinding(line, message))
    lowered = stripped.lower()
    for fragment in SENSITIVE_PATH_FRAGMENTS:
        if fragment in lowered:
            findings.append(SecurityFinding(0, "access to host credentials or system files is prohibited."))
            break
    return findings


def find_security_issues(code: str, language: str = "python") -> list[SecurityFinding]:
    """Return every static security finding in ``code`` (empty list = OK).

    Python code with a syntax error returns no findings: running it simply
    produces a SyntaxError, which is the most useful feedback for the user.
    """
    if language in _PATTERN_RULES:
        return _pattern_findings(code, language)
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    visitor = _SecurityVisitor()
    visitor.visit(tree)
    return visitor.findings


def check_security(code: str, language: str = "python") -> tuple[bool, str]:
    findings = find_security_issues(code, language)
    if not findings:
        return True, ""
    details = "; ".join(str(f) for f in findings[:5])
    more = f" (+{len(findings) - 5} more)" if len(findings) > 5 else ""
    return False, f"Security Warning: {details}{more}"


def isolated_env(workdir: str) -> dict[str, str]:
    """Minimal environment without any host/app credentials."""
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR") if k in os.environ}
    env.update({
        "HOME": workdir,
        "TMPDIR": workdir,
        "TEMP": workdir,
        "TMP": workdir,
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "NODE_OPTIONS": "",
        "NO_COLOR": "1",
    })
    return env


def _limit_resources(cpu_seconds: int, profile: str) -> None:  # pragma: no cover - runs in child
    """Applied in the child process just before the program starts.

    "strict" (Python): 1 GB address space and no forking at all.
    "runtime" (Node.js, JVM): these runtimes need worker threads and reserve
    large virtual address ranges, so only CPU, file-size and file-descriptor
    limits apply; memory is capped by runtime flags (-Xmx, --max-old-space-size)
    and, in container mode, by the sandbox container's cgroup.
    """
    os.setsid()
    limits = [
        (resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1)),
        (resource.RLIMIT_FSIZE, (20 * 1024 * 1024,) * 2),      # 20 MB files
        (resource.RLIMIT_CORE, (0, 0)),
    ]
    if profile == "strict":
        limits.append((resource.RLIMIT_AS, (1024 * 1024 * 1024,) * 2))  # 1 GB memory
        limits.append((resource.RLIMIT_NOFILE, (256, 256)))
        # No forking at all (blocks fork bombs / shelling out). Ignored for root.
        if hasattr(resource, "RLIMIT_NPROC") and os.getuid() != 0:
            limits.append((resource.RLIMIT_NPROC, (0, 0)))
    else:
        limits.append((resource.RLIMIT_NOFILE, (1024, 1024)))
    for which, value in limits:
        try:
            resource.setrlimit(which, value)
        except (ValueError, OSError):
            pass


@dataclass
class RunResult:
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool
    execution_time: float


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n... [Output truncated: maximum limit exceeded]"


def run_process(
    command: list[str],
    workdir: str,
    timeout: float,
    max_output: int,
    profile: str = "strict",
    cpu_seconds: int | None = None,
) -> RunResult:
    """Run ``command`` inside ``workdir`` with a minimal environment and limits."""
    preexec = None
    if resource is not None:
        cpu = cpu_seconds or max(1, int(timeout) + 1)
        preexec = lambda: _limit_resources(cpu, profile)  # noqa: E731

    started = time.perf_counter()
    try:
        process = subprocess.Popen(
            command,
            cwd=workdir,
            env=isolated_env(workdir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            preexec_fn=preexec,
        )
    except OSError as error:
        return RunResult("", f"Failed to start {command[0]}: {error}", -1, False, 0.0)

    try:
        stdout, stderr = process.communicate(timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        _kill_process_group(process)
        stdout, stderr = process.communicate()
        timed_out = True
    elapsed = round(time.perf_counter() - started, 3)

    return RunResult(
        stdout=_truncate(stdout or "", max_output),
        stderr=_truncate(stderr or "", max_output),
        returncode=process.returncode if not timed_out else -1,
        timed_out=timed_out,
        execution_time=elapsed,
    )


def run_python(args: list[str], workdir: str, timeout: float, max_output: int) -> RunResult:
    """Run ``python -E -s <args>`` (ignores PYTHON* variables and user site-packages).

    Not ``-I``: isolated mode also drops the script's own directory from
    sys.path, which would break imports between files of a multi-file project.
    """
    return run_process([sys.executable, "-E", "-s", *args], workdir, timeout, max_output, "strict")


def _kill_process_group(process: subprocess.Popen) -> None:
    try:
        if resource is not None:
            os.killpg(process.pid, signal.SIGKILL)
        else:  # pragma: no cover - Windows
            process.kill()
    except (ProcessLookupError, PermissionError, OSError):
        process.kill()
