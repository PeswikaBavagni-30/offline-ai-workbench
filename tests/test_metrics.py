from backend.main import parse_porcelain
from backend.metrics import (
    count_requirements,
    extract_analysis_metrics,
    parse_pytest_summary,
    parse_traceability,
)

MATRIX = """
| Requirement ID | Requirement | Related Code Function | Related Test Case | Coverage Status |
|---|---|---|---|---|
| REQ-001 | Add | add() | test_add() | Covered |
| REQ-002 | Divide | divide() | None | Partially Covered |
| REQ-003 | Log | None | None | Not Covered |
| REQ-004 | Sub | sub() | test_sub() | **Covered** |
"""


def test_traceability_does_not_count_partial_or_not_covered_as_covered():
    assert parse_traceability(MATRIX) == {"total": 4, "covered": 2, "partial": 1, "not_covered": 1}


def test_count_requirements_uses_unique_ids():
    text = "REQ-001: add\nREQ-002: divide\nSee REQ-001 again\n# Heading that is long enough"
    assert count_requirements(text) == 2


def test_count_requirements_without_ids():
    assert count_requirements("The system must add numbers.\n\n# Title\nThe system must log.") == 2
    assert count_requirements("") == 0


def test_extract_analysis_metrics():
    report = "# Report\nAll good.\nMETRICS: security_issues=2; quality_issues=3"
    cleaned, security, quality = extract_analysis_metrics(report)
    assert (security, quality) == (2, 3)
    assert "METRICS" not in cleaned
    assert extract_analysis_metrics("no metrics") == ("no metrics", None, None)


def test_parse_pytest_summary():
    assert parse_pytest_summary("..F\n1 failed, 2 passed, 1 error in 0.12s") == {"passed": 2, "failed": 1, "errors": 1}
    assert parse_pytest_summary("garbage") == {"passed": 0, "failed": 0, "errors": 0}


def test_git_porcelain_keeps_full_filenames():
    # The old parser stripped the leading space and cut the first letter off.
    output = " M main.py\nM  tests.py\nMM both.py\n?? new.md\nR  old.py -> renamed.py\n"
    parsed = parse_porcelain(output)
    assert parsed["modified"] == ["main.py", "both.py"]
    assert parsed["staged"] == ["tests.py", "both.py", "renamed.py"]
    assert parsed["untracked"] == ["new.md"]
