"""Code generation/editing, running, testing and AI fixes."""

from fastapi import APIRouter, HTTPException

from backend import ai, prompts
from backend.deps import AiQuota, RunQuota, execute, require_code_execution
from backend.languages import get_language, test_files
from backend.schemas import CodeRequest, FixCodeRequest, RunCodeRequest, TestExecutionRequest, TestGenerationRequest

router = APIRouter(tags=["code"])


def first_test(files: dict[str, str], language: str) -> str:
    tests = test_files(files, language)
    return tests[sorted(tests)[0]] if tests else ""


@router.post("/generate-code", dependencies=[AiQuota])
def generate_code(data: CodeRequest):
    """Create or edit a project. Returns only the files that changed."""
    files, language, entry = data.resolve()
    changed, deleted = ai.ask_for_files(prompts.project_edit_prompt(data.instruction, files, language, entry), entry)
    if not changed and not deleted:
        raise HTTPException(status_code=502, detail="The model returned no code. Try rephrasing the instruction.")
    merged = {**{p: c for p, c in files.items() if p not in deleted}, **changed}
    return {"files": changed, "deleted": deleted, "code": merged.get(entry, ""), "entry": entry}


@router.post("/run-code", dependencies=[RunQuota])
def run_code(data: RunCodeRequest):
    require_code_execution()
    files, language, entry = data.resolve()
    return execute(files, language, "run", entry)


@router.post("/generate-tests", dependencies=[AiQuota])
def generate_tests(data: TestGenerationRequest):
    files, language, _entry = data.resolve()
    spec = get_language(language)
    changed, _deleted = ai.ask_for_files(
        prompts.tests_prompt(files, language, data.instruction, data.requirements), spec.default_test
    )
    tests = test_files(changed, language)
    if not tests:
        raise HTTPException(status_code=502, detail="The model returned no test files.")
    return {"files": tests, "tests": tests[sorted(tests)[0]]}


@router.post("/run-tests", dependencies=[RunQuota])
def run_tests(data: TestExecutionRequest):
    require_code_execution()
    files, language, entry = data.resolve()
    return execute(files, language, "test", entry)


@router.post("/fix-code", dependencies=[AiQuota])
def fix_code(data: FixCodeRequest):
    files, language, entry = data.resolve()
    changed, deleted = ai.ask_for_files(prompts.fix_prompt(files, data.error, language), entry)
    if not changed:
        raise HTTPException(status_code=502, detail="The model returned no corrected code.")
    merged = {**{p: c for p, c in files.items() if p not in deleted}, **changed}
    tests_changed = any(p in test_files(changed, language) for p in changed) or any(
        p in test_files(files, language) for p in deleted
    )
    return {
        "files": changed,
        "deleted": deleted,
        "code": merged.get(entry, ""),
        "tests": first_test(merged, language),
        "tests_changed": tests_changed,
    }
