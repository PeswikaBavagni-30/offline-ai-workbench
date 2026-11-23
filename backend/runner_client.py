"""Send code to the right place: the local process sandbox or the runner container."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from backend import config, executor


def _post(path: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        f"{config.SANDBOX_URL}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-Sandbox-Token": config.SANDBOX_TOKEN},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


PROCESS_MODE_REFUSED = (
    "Code execution needs the sandbox container in multi-user mode (AUTH_MODE=accounts). "
    "Set SANDBOX_URL (docker-compose does this), or ALLOW_PROCESS_SANDBOX=true for a trusted single machine."
)


def execute(job: dict) -> dict:
    """Run a job and always return a result dict (never raises)."""
    if not config.SANDBOX_URL:
        if not config.process_sandbox_allowed():
            result = {"output": "", "error": PROCESS_MODE_REFUSED, "returncode": 1, "execution_time": 0,
                      "sandbox": "refused"}
            if job.get("mode") == "test":
                result.update(passed=0, failed=0, errors=1, coverage_percent=None)
            return result
        result = executor.execute(job)
        result["sandbox"] = "process"
        return result

    budget = float(job.get("timeout") or config.RUN_TESTS_TIMEOUT) * config.JAVA_TIMEOUT_FACTOR + 30
    try:
        result = _post("/execute", job, timeout=budget)
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:500]
        result = {"output": "", "error": f"Sandbox rejected the job (HTTP {error.code}): {detail}", "returncode": 1}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        result = {"output": "", "error": f"Sandbox service unreachable at {config.SANDBOX_URL}: {error}",
                  "returncode": 1}
    result.setdefault("execution_time", 0)
    if job.get("mode") == "test":
        for key in ("passed", "failed"):
            result.setdefault(key, 0)
        result.setdefault("errors", 0 if result.get("returncode") == 0 else 1)
        result.setdefault("coverage_percent", None)
    result["sandbox"] = "container"
    return result


def status() -> dict:
    """Where code runs and which languages are available there."""
    if not config.SANDBOX_URL:
        if not config.process_sandbox_allowed():
            off = {"run": False, "test": False}
            return {"mode": "process", "reachable": False, "error": PROCESS_MODE_REFUSED,
                    "languages": {lang: dict(off) for lang in executor.known_languages()}}
        return {"mode": "process", "reachable": True, "languages": executor.available_languages()}
    try:
        request = urllib.request.Request(
            f"{config.SANDBOX_URL}/health", headers={"X-Sandbox-Token": config.SANDBOX_TOKEN}
        )
        with urllib.request.urlopen(request, timeout=3) as response:
            data = json.loads(response.read().decode())
        return {"mode": "container", "reachable": True, "languages": data.get("languages", {}),
                "runtime": data.get("runtime", "")}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        return {"mode": "container", "reachable": False, "languages": {}, "error": str(error)}
