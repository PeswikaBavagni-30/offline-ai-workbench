"""Run and test multi-file projects in Python, JavaScript (Node.js) or Java.

This module is used in two places:
  * directly by the API (process mode, the default), and
  * by the sandbox runner container (container mode, see sandbox_runner/).
It must therefore only depend on the standard library and the small, pure
backend modules config, languages and sandbox.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from backend import config
from backend.languages import (
    LANGUAGES,
    get_language,
    is_test_file,
    java_class_name,
    source_files,
    test_files,
)
from backend.sandbox import RunResult, check_security, run_process

PATH_PART = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", "out", "build", "target"}


class ProjectFilesError(ValueError):
    pass


def normalize_path(path: str) -> str:
    """Validate a project-relative file path; reject anything that could escape."""
    raw = (path or "").replace("\\", "/").strip()
    clean = raw.strip("/")
    parts = clean.split("/")
    if (
        not clean
        or raw.startswith("/")
        or re.match(r"^[A-Za-z]:", raw)
        or len(clean) > 200
        or len(parts) > 8
        or any(not PATH_PART.match(part) for part in parts)
        or parts[0] in SKIP_DIRS
    ):
        raise ProjectFilesError(
            f"Invalid file path '{path}'. Use relative paths made of letters, numbers, '_', '-' and '.'."
        )
    return clean


def validate_files(files: dict[str, str]) -> dict[str, str]:
    if not isinstance(files, dict):
        raise ProjectFilesError("files must be an object of {path: content}.")
    if len(files) > config.MAX_PROJECT_FILES:
        raise ProjectFilesError(f"Too many files (limit {config.MAX_PROJECT_FILES}).")
    normalized: dict[str, str] = {}
    total = 0
    for path, content in files.items():
        if not isinstance(content, str):
            raise ProjectFilesError(f"Content of '{path}' must be text.")
        total += len(content.encode("utf-8"))
        normalized[normalize_path(path)] = content
    if total > config.MAX_PROJECT_BYTES:
        raise ProjectFilesError(f"Project too large (limit {config.MAX_PROJECT_BYTES // 1024} KB).")
    return normalized


def write_files(workdir: str, files: dict[str, str]) -> None:
    for path, content in files.items():
        target = os.path.join(workdir, *path.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)


def available_languages() -> dict[str, dict]:
    """Which languages this machine can run (and test)."""
    has_node = shutil.which("node") is not None
    has_java = shutil.which("java") is not None and shutil.which("javac") is not None
    return {
        "python": {"run": True, "test": True},
        "javascript": {"run": has_node, "test": has_node},
        "java": {"run": has_java, "test": has_java and os.path.exists(config.JUNIT_JAR)},
    }


def _result(run: RunResult, **extra) -> dict:
    return {
        "output": run.stdout,
        "error": run.stderr,
        "returncode": run.returncode,
        "timed_out": run.timed_out,
        "execution_time": run.execution_time,
        **extra,
    }


def _error(message: str, **extra) -> dict:
    return {"output": "", "error": message, "returncode": 1, "timed_out": False, "execution_time": 0, **extra}


def _timeout_note(result: dict, timeout: float) -> dict:
    if result.get("timed_out"):
        note = f"Execution stopped: time limit exceeded ({timeout:g}s)."
        result["error"] = f"{result['error']}\n{note}" if result.get("error") else note
    return result


# --------------------------------------------------------------------------- #
# Python
# --------------------------------------------------------------------------- #

COVERAGE_RC = "[run]\nomit =\n    test_*.py\n    *_test.py\n    tests.py\n    conftest.py\n    tests/*\n    */tests/*\n"


def _python(files: dict[str, str], mode: str, entry: str, workdir: str, timeout: float) -> dict:
    if mode == "run":
        run = run_process([sys.executable, "-E", "-s", entry], workdir, timeout, config.MAX_OUTPUT_LEN)
        return _result(run)

    tests = sorted(test_files(files, "python"))
    args = [sys.executable, "-E", "-s", "-m", "pytest", *tests, "-q", "-p", "no:cacheprovider", "--rootdir", workdir]
    try:
        import pytest_cov  # noqa: F401

        measure = True
    except ImportError:
        measure = False
    if measure:
        with open(os.path.join(workdir, ".workbench-coveragerc"), "w", encoding="utf-8") as handle:
            handle.write(COVERAGE_RC)
        args += ["--cov=.", "--cov-config=.workbench-coveragerc", "--cov-report=json:.workbench-coverage.json"]

    run = run_process(args, workdir, timeout, config.MAX_OUTPUT_LEN)
    coverage = None
    report = os.path.join(workdir, ".workbench-coverage.json")
    if measure and os.path.exists(report):
        try:
            with open(report, encoding="utf-8") as handle:
                coverage = round(json.load(handle).get("totals", {}).get("percent_covered", 0))
        except (OSError, ValueError):
            coverage = None
    return _result(run, **parse_pytest(run.stdout), coverage_percent=coverage)


def parse_pytest(output: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "errors": 0}
    summary = ""
    for line in reversed((output or "").splitlines()):
        if re.search(r"\b(passed|failed|errors?|no tests ran)\b", line) and re.search(r"\bin [\d.]+s\b", line):
            summary = line
            break
    for key, pattern in (("passed", r"(\d+) passed"), ("failed", r"(\d+) failed"), ("errors", r"(\d+) errors?")):
        match = re.search(pattern, summary)
        if match:
            counts[key] = int(match.group(1))
    return counts


# --------------------------------------------------------------------------- #
# JavaScript (Node.js)
# --------------------------------------------------------------------------- #

_NODE_VERSION: tuple[int, int] | None = None


def _node_version(node: str) -> tuple[int, int]:
    global _NODE_VERSION
    if _NODE_VERSION is None:
        try:
            out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout
            major, minor = re.match(r"v(\d+)\.(\d+)", out.strip()).groups()
            _NODE_VERSION = (int(major), int(minor))
        except (OSError, subprocess.SubprocessError, AttributeError):
            _NODE_VERSION = (0, 0)
    return _NODE_VERSION


def _node_permission_flags(node: str, workdir: str) -> list[str]:
    """Node's permission model: read only the project, no writes, no child
    processes, no workers, no native addons. Enforced by the runtime, so it
    holds even when code slips past the static checks."""
    major, minor = _node_version(node)
    if major < 20:
        return []
    flags = ["--permission" if major >= 22 else "--experimental-permission", f"--allow-fs-read={workdir}/*"]
    if (major, minor) >= (20, 11):
        flags.append("--disable-warning=ExperimentalWarning")
    return flags


def _javascript(files: dict[str, str], mode: str, entry: str, workdir: str, timeout: float) -> dict:
    node = shutil.which("node")
    if not node:
        return _error("Node.js is not installed on the execution server.")
    base = [node, "--max-old-space-size=256", "--disallow-code-generation-from-strings"]
    cpu = int(timeout * 4) + 2
    if mode == "run":
        run = run_process([*base, *_node_permission_flags(node, workdir), entry], workdir, timeout,
                          config.MAX_OUTPUT_LEN, "runtime", cpu)
        return _result(run)

    tests = sorted(test_files(files, "javascript"))
    if config.IN_SANDBOX_CONTAINER:
        # The container is the security boundary: run with `node --test` for coverage.
        run = run_process(
            [*base, "--test", "--test-reporter=spec", "--experimental-test-coverage", *tests],
            workdir, timeout, config.MAX_OUTPUT_LEN, "runtime", cpu,
        )
        return _result(run, **parse_node_tests(run.stdout, "javascript"))

    # Local process mode: load every test file in ONE process under the permission
    # model (no child processes). Node can't measure coverage in this mode.
    runner = os.path.join(workdir, ".workbench-tests.cjs")
    with open(runner, "w", encoding="utf-8") as handle:
        handle.write("".join(f"require({json.dumps('./' + path)});\n" for path in tests))
    run = run_process(
        [*base, *_node_permission_flags(node, workdir), "--test-reporter=spec", runner],
        workdir, timeout, config.MAX_OUTPUT_LEN, "runtime", cpu,
    )
    counts = parse_node_tests(run.stdout, "javascript")
    counts["coverage_percent"] = None
    return _result(run, **counts, coverage_note="JavaScript coverage is measured in the sandbox container only.")


def parse_node_tests(output: str, language: str = "javascript") -> dict:
    """Parse the summary and coverage table printed by `node --test`."""
    counts = {"passed": 0, "failed": 0, "errors": 0, "coverage_percent": None}
    for key, name in (("passed", "pass"), ("failed", "fail"), ("errors", "cancelled")):
        match = re.search(rf"^[ℹ#]\s*{name}\s+(\d+)\s*$", output or "", re.MULTILINE)
        if match:
            counts[key] = int(match.group(1))
    percents = []
    for match in re.finditer(r"^[ℹ#]\s*([^\s|][^|]*?)\s*\|\s*([\d.]+)\s*\|", output or "", re.MULTILINE):
        path = match.group(1).strip()
        if path in ("file", "all files") or is_test_file(path, language):
            continue
        percents.append(float(match.group(2)))
    if percents:
        counts["coverage_percent"] = round(sum(percents) / len(percents))
    return counts


# --------------------------------------------------------------------------- #
# Java
# --------------------------------------------------------------------------- #

def _java(files: dict[str, str], mode: str, entry: str, workdir: str, timeout: float) -> dict:
    javac, java = shutil.which("javac"), shutil.which("java")
    if not javac or not java:
        return _error("A Java JDK (javac + java) is not installed on the execution server.")
    junit = config.JUNIT_JAR
    if mode == "test" and not os.path.exists(junit):
        return _error(f"JUnit is not installed on the execution server (expected at {junit}; set JUNIT_JAR).")

    cpu = int(timeout * 4) + 2
    compile_set = source_files(files, "java")
    if mode == "test":
        compile_set = {**compile_set, **test_files(files, "java")}
    if not compile_set:
        return _error("No Java source files to compile.")

    classpath = ["-cp", junit] if mode == "test" else []
    compiled = run_process(
        [javac, "-J-Xmx256m", "-encoding", "UTF-8", "-d", "out", *classpath, *sorted(compile_set)],
        workdir, timeout, config.MAX_OUTPUT_LEN, "runtime", cpu,
    )
    if compiled.returncode != 0:
        result = _result(compiled, compile_error=True)
        result["error"] = "Compilation failed:\n" + (compiled.stderr or compiled.stdout)
        if mode == "test":
            result.update(passed=0, failed=0, errors=1, coverage_percent=None)
        return result

    remaining = max(2.0, timeout - compiled.execution_time)
    if mode == "run":
        main_class = java_class_name(entry, files[entry])
        run = run_process([java, "-Xmx256m", "-cp", "out", main_class], workdir, remaining,
                          config.MAX_OUTPUT_LEN, "runtime", cpu)
        result = _result(run)
    else:
        run = run_process(
            [java, "-Xmx256m", "-jar", junit, "execute", "--class-path", "out", "--scan-class-path",
             "--disable-banner", "--disable-ansi-colors", "--details=tree"],
            workdir, remaining, config.MAX_OUTPUT_LEN, "runtime", cpu,
        )
        result = _result(run, **parse_junit(run.stdout), coverage_percent=None)
    result["execution_time"] = round(result["execution_time"] + compiled.execution_time, 3)
    return result


def parse_junit(output: str) -> dict[str, int]:
    """Parse the JUnit Platform console launcher summary box."""
    counts = {"passed": 0, "failed": 0, "errors": 0}
    for key, word in (("passed", "successful"), ("failed", "failed"), ("errors", "aborted")):
        match = re.search(rf"\[\s*(\d+)\s+tests\s+{word}\s*\]", output or "")
        if match:
            counts[key] = int(match.group(1))
    return counts


RUNNERS = {"python": _python, "javascript": _javascript, "java": _java}


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def execute(job: dict) -> dict:
    """Run (mode="run") or test (mode="test") a project.

    job = {"language", "files": {path: content}, "mode", "entry"?, "timeout"?}
    """
    try:
        spec = get_language(job.get("language"))
        files = validate_files(job.get("files") or {})
    except ValueError as error:
        return _error(str(error))

    mode = job.get("mode", "run")
    language = spec.id
    entry = job.get("entry") or spec.default_entry
    timeout = float(job.get("timeout") or (config.RUN_TESTS_TIMEOUT if mode == "test" else config.RUN_CODE_TIMEOUT))
    if language == "java":
        timeout *= config.JAVA_TIMEOUT_FACTOR
    test_counts = {"passed": 0, "failed": 0, "errors": 1, "coverage_percent": None} if mode == "test" else {}

    if mode == "run":
        try:
            entry = normalize_path(entry)
        except ValueError as error:
            return _error(str(error))
        if entry not in files:
            return _error(f"Entry file '{entry}' does not exist. Pick the file to run.")
    elif not test_files(files, language):
        return _error(
            f"No {spec.label} test files found (expected names like {spec.default_test}).", **test_counts
        )

    for path, content in files.items():
        if path.lower().endswith(spec.extensions):
            is_safe, message = check_security(content, language)
            if not is_safe:
                return _error(
                    f"Execution Blocked ({path}): {message}\n"
                    "Notice: code is checked statically before running; see the security notes in DEPLOYMENT.md.",
                    security_blocked=True,
                    **test_counts,
                )

    with tempfile.TemporaryDirectory(prefix="workbench_") as workdir:
        write_files(workdir, files)
        result = RUNNERS[language](files, mode, entry, workdir, timeout)
    if mode == "test" and result.get("timed_out"):
        result["errors"] = max(result.get("errors", 0), 1)
    result["language"] = language
    return _timeout_note(result, timeout)


def known_languages() -> list[str]:
    return list(LANGUAGES)
