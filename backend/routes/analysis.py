"""Traceability, debugger, documentation, code review (JSON + streaming) and full analysis."""

from collections.abc import Iterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend import ai, config, prompts
from backend.deps import AiQuota, CurrentUser, charge, execute
from backend.languages import source_files, test_files
from backend.metrics import count_requirements, extract_analysis_metrics, parse_traceability
from backend.sandbox import find_security_issues
from backend.schemas import (
    AnalysisRequest,
    DebugRequest,
    DocumentationRequest,
    FullAnalysisRequest,
    TraceabilityRequest,
)

router = APIRouter(tags=["analysis"])


def text_stream(chunks: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(
        chunks,
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/generate-traceability", dependencies=[AiQuota])
def generate_traceability(request: TraceabilityRequest):
    files, language, _entry = request.resolve()
    traceability = ai.ask_code_model(prompts.traceability_prompt(request.requirements, files, language))
    return {"traceability": traceability, "summary": parse_traceability(traceability)}


@router.post("/debug-code", dependencies=[AiQuota])
def debug_code(request: DebugRequest):
    files, language, _entry = request.resolve()
    return {"debug": ai.ask_code_model(prompts.debug_prompt(files, request.error, language))}


@router.post("/generate-documentation", dependencies=[AiQuota])
def generate_documentation(request: DocumentationRequest):
    files, language, _entry = request.resolve()
    return {"documentation": ai.ask_code_model(prompts.documentation_prompt(files, language))}


@router.post("/analyze-code", dependencies=[AiQuota])
def analyze_code(request: AnalysisRequest):
    files, language, _entry = request.resolve()
    report, security_issues, quality_issues = extract_analysis_metrics(
        ai.ask_code_model(prompts.analysis_prompt(files, language))
    )
    return {"analysis": report, "security_issues": security_issues, "quality_issues": quality_issues}


@router.post("/stream/analyze-code", dependencies=[AiQuota])
def stream_analyze_code(request: AnalysisRequest):
    files, language, _entry = request.resolve()
    return text_stream(ai.stream_model(config.CODE_MODEL, prompts.analysis_prompt(files, language)))


@router.post("/stream/generate-documentation", dependencies=[AiQuota])
def stream_generate_documentation(request: DocumentationRequest):
    files, language, _entry = request.resolve()
    return text_stream(ai.stream_model(config.CODE_MODEL, prompts.documentation_prompt(files, language)))


@router.post("/stream/debug-code", dependencies=[AiQuota])
def stream_debug_code(request: DebugRequest):
    files, language, _entry = request.resolve()
    return text_stream(ai.stream_model(config.CODE_MODEL, prompts.debug_prompt(files, request.error, language)))


@router.post("/stream/generate-traceability", dependencies=[AiQuota])
def stream_generate_traceability(request: TraceabilityRequest):
    files, language, _entry = request.resolve()
    return text_stream(ai.stream_model(
        config.CODE_MODEL, prompts.traceability_prompt(request.requirements, files, language)
    ))


@router.post("/run-full-analysis")
def run_full_analysis(data: FullAnalysisRequest, user: CurrentUser):
    files, language, entry = data.resolve()
    has_tests = bool(test_files(files, language))
    charge(user, "ai", 3 if data.requirements.strip() else 2)
    if config.ENABLE_CODE_EXECUTION:
        charge(user, "run", 2 if has_tests else 1)

    static_findings = []
    for path, content in source_files(files, language).items():
        static_findings += [f"{path}: {f}" for f in find_security_issues(content, language)]
    is_safe = not static_findings
    security_message = "; ".join(static_findings[:5])

    run_result = None
    test_result = None
    if config.ENABLE_CODE_EXECUTION:
        if entry in files:
            run_result = execute(files, language, "run", entry)
        if has_tests:
            test_result = execute(files, language, "test", entry)

    notes: list[str] = []
    analysis_report, ai_security, ai_quality = "", None, None
    try:
        analysis_report, ai_security, ai_quality = extract_analysis_metrics(
            ai.ask_code_model(prompts.analysis_prompt(files, language))
        )
    except HTTPException as error:
        notes.append(f"Code analysis skipped: {error.detail}")

    traceability_report = ""
    if data.requirements.strip():
        try:
            traceability_report = ai.ask_code_model(prompts.traceability_prompt(data.requirements, files, language))
        except HTTPException as error:
            notes.append(f"Traceability skipped: {error.detail}")

    documentation_report = ""
    try:
        documentation_report = ai.ask_code_model(prompts.documentation_prompt(files, language))
    except HTTPException as error:
        notes.append(f"Documentation skipped: {error.detail}")

    if test_result and test_result.get("coverage_note"):
        notes.append(test_result["coverage_note"])

    tests_total = sum(test_result.get(k, 0) for k in ("passed", "failed", "errors")) if test_result else 0
    tests_passed_count = test_result.get("passed", 0) if test_result else 0
    pass_rate = round(tests_passed_count / tests_total * 100) if tests_total else None
    coverage = test_result.get("coverage_percent") if test_result else None

    security_warnings = len(static_findings) + (ai_security or 0)
    quality_issues = ai_quality or 0
    if run_result is not None and run_result.get("returncode") != 0:
        quality_issues += 1
    if test_result:
        quality_issues += test_result.get("failed", 0) + test_result.get("errors", 0)

    trace = parse_traceability(traceability_report)
    requirements_total = trace["total"] or count_requirements(data.requirements)
    requirements_covered = trace["covered"] if trace["total"] else 0

    production_ready = (
        tests_total > 0
        and tests_passed_count == tests_total
        and security_warnings == 0
        and quality_issues == 0
        and (requirements_total == 0 or requirements_covered == requirements_total)
    )

    report = {
        "tests_passed": tests_passed_count,
        "tests_total": tests_total,
        "pass_rate_percent": pass_rate,
        "coverage_percent": coverage,
        "security_warnings": security_warnings,
        "quality_issues": quality_issues,
        "metrics_from_ai": ai_security is not None,
        "requirements_covered": requirements_covered,
        "requirements_partial": trace["partial"],
        "requirements_total": requirements_total,
        "documentation_generated": bool(documentation_report),
        "summary": "Project is production ready" if production_ready else "Review recommended before deployment",
        "notes": notes,
        "language": language,
    }

    return {
        "report": report,
        "code_output": run_result,
        "test_results": test_result,
        "analysis": analysis_report,
        "traceability": traceability_report,
        "documentation": documentation_report,
        "security_check": {"is_safe": is_safe, "message": security_message},
    }
