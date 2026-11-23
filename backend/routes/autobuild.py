"""Auto Build: requirements → code → tests → run → AI fix loop → traceability.

The endpoint is async and streams NDJSON events. Blocking work (model calls,
test runs) happens in worker threads. If the client disconnects (or presses
Stop), Starlette cancels the stream: the current await is abandoned, the
``finally`` block sets the cancel event, the in-flight model stream is closed
(so Ollama stops generating) and no further steps run.
"""

from __future__ import annotations

import functools
import json
import re
import threading

import anyio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend import ai, config, prompts
from backend.deps import CurrentUser, charge, execute
from backend.languages import get_language, source_files, test_files
from backend.metrics import parse_traceability
from backend.routes.code import first_test
from backend.schemas import AutoBuildRequest

router = APIRouter(tags=["auto-build"])


def _failure_text(result: dict, limit: int = 6000) -> str:
    text = "\n".join(part for part in (result.get("output", ""), result.get("error", "")) if part)
    return text[-limit:] or "Tests failed without output."


def tests_passed(result: dict) -> bool:
    return result.get("returncode") == 0 and result.get("passed", 0) > 0


@router.post("/auto-build")
async def auto_build(data: AutoBuildRequest, user: CurrentUser):
    try:
        spec = get_language(data.language)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    language = spec.id
    charge(user, "ai", 3 + data.max_fix_attempts)
    if config.ENABLE_CODE_EXECUTION:
        charge(user, "run", 1 + data.max_fix_attempts)

    cancel = threading.Event()

    async def in_thread(fn, *args, **kwargs):
        return await anyio.to_thread.run_sync(functools.partial(fn, *args, **kwargs), abandon_on_cancel=True)

    async def events():
        state = {"files": {}, "language": language, "entry": spec.default_entry, "test_results": None,
                 "traceability": "", "fix_attempts": 0, "success": False}
        current = "code"

        def emit(kind: str, **payload) -> str:
            return json.dumps({"type": kind, **payload}) + "\n"

        def snapshot() -> dict:
            return {"files": state["files"], "code": state["files"].get(state["entry"], ""),
                    "tests": first_test(state["files"], language)}

        try:
            yield emit("step", step="code", status="running", detail=f"Writing {spec.label} code for the requirements…")
            code_files, _ = await in_thread(
                ai.ask_for_files,
                prompts.code_from_requirements_prompt(data.requirements, data.instruction, language),
                spec.default_entry, cancel=cancel,
            )
            code_files = source_files(code_files, language) or code_files
            if not code_files:
                raise HTTPException(status_code=502, detail="The model returned no code.")
            state["files"] = code_files
            if spec.default_entry not in code_files:
                state["entry"] = sorted(code_files)[0]
            lines = sum(len(c.splitlines()) for c in code_files.values())
            yield emit("step", step="code", status="done",
                       detail=f"{len(code_files)} file{'s' if len(code_files) != 1 else ''}, {lines} lines",
                       **snapshot())

            current = "tests"
            yield emit("step", step="tests", status="running", detail=f"Writing {spec.test_framework} tests…")
            new_tests, _ = await in_thread(
                ai.ask_for_files,
                prompts.tests_prompt(state["files"], language, "", data.requirements),
                spec.default_test, cancel=cancel,
            )
            new_tests = test_files(new_tests, language)
            if not new_tests:
                raise HTTPException(status_code=502, detail="The model returned no test files.")
            state["files"] = {**state["files"], **new_tests}
            count = sum(len(re.findall(r"\b(?:def test_|test\(|@Test\b|it\()", c)) for c in new_tests.values())
            yield emit("step", step="tests", status="done", detail=f"{count} tests written", **snapshot())

            if not config.ENABLE_CODE_EXECUTION:
                yield emit("step", step="run", status="skipped", detail="Code execution is disabled on this server.")
            else:
                for attempt in range(data.max_fix_attempts + 1):
                    current = "run"
                    yield emit("step", step="run", status="running", attempt=attempt + 1,
                               detail="Running tests…" if attempt == 0 else f"Re-running tests (after fix {attempt})…")
                    result = await in_thread(execute, state["files"], language, "test", state["entry"])
                    state["test_results"] = result
                    state["success"] = tests_passed(result)
                    summary = f"{result['passed']} passed, {result['failed']} failed, {result['errors']} errors"
                    yield emit("step", step="run", status="done" if state["success"] else "failed",
                               attempt=attempt + 1, detail=summary, test_results=result)
                    if (state["success"] or result.get("security_blocked") or result.get("sandbox") == "refused"
                            or attempt == data.max_fix_attempts):
                        break

                    current = "fix"
                    yield emit("step", step="fix", status="running", attempt=attempt + 1,
                               detail=f"AI is fixing the failures (attempt {attempt + 1} of {data.max_fix_attempts})…")
                    changed, deleted = await in_thread(
                        ai.ask_for_files,
                        prompts.fix_prompt(state["files"], _failure_text(result), language),
                        state["entry"], cancel=cancel,
                    )
                    state["files"] = {**{p: c for p, c in state["files"].items() if p not in deleted}, **changed}
                    state["fix_attempts"] = attempt + 1
                    yield emit("step", step="fix", status="done", attempt=attempt + 1,
                               detail="Updated " + (", ".join(sorted(changed)) or "nothing"), **snapshot())

            current = "traceability"
            yield emit("step", step="traceability", status="running", detail="Mapping requirements to code and tests…")
            traceability = await in_thread(
                ai.ask_code_model, prompts.traceability_prompt(data.requirements, state["files"], language),
                cancel=cancel,
            )
            state["traceability"] = traceability
            trace = parse_traceability(traceability)
            yield emit("step", step="traceability", status="done",
                       detail=f"{trace['covered']}/{trace['total']} requirements covered", traceability=traceability)

            yield emit("result", **{**state, **snapshot()})
        except ai.Cancelled:
            return
        except HTTPException as error:
            yield emit("step", step=current, status="error", detail=str(error.detail))
            yield emit("error", detail=str(error.detail), **state)
        finally:
            cancel.set()  # stops any model call still running in a worker thread

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
