"""Deterministic parsing helpers used to build the project report."""

from __future__ import annotations

import re

REQ_ID_PATTERN = re.compile(r"\bREQ[-_ ]?(\d+)\b", re.IGNORECASE)
METRICS_LINE_PATTERN = re.compile(
    r"^\s*METRICS:\s*security_issues\s*=\s*(\d+)\s*[;,]\s*quality_issues\s*=\s*(\d+)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def count_requirements(text: str) -> int:
    """Count requirements: unique REQ-IDs if present, otherwise non-empty lines.

    Headings (``#``), table separators and very short lines are ignored when
    falling back to line counting.
    """
    if not text or not text.strip():
        return 0
    ids = {int(match) for match in REQ_ID_PATTERN.findall(text)}
    if ids:
        return len(ids)
    return sum(
        1
        for line in text.splitlines()
        if len(line.strip()) > 8 and not line.strip().startswith(("#", "|-", "---"))
    )


def _normalise_status(cell: str) -> str:
    return re.sub(r"[^a-z ]", "", cell.lower()).strip()


def parse_traceability(markdown: str) -> dict[str, int]:
    """Count rows by coverage status in the traceability Markdown table.

    The status is the last column. "Partially Covered" and "Not Covered" are
    counted separately, never as "Covered".
    """
    counts = {"total": 0, "covered": 0, "partial": 0, "not_covered": 0}
    for line in (markdown or "").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or all(set(c) <= set("-: ") for c in cells):
            continue  # separator row
        status = _normalise_status(cells[-1])
        if status == "coverage status":
            continue  # header row
        if status in ("covered", "fully covered"):
            counts["covered"] += 1
        elif status.startswith("partial"):
            counts["partial"] += 1
        elif status.startswith("not") or status == "uncovered":
            counts["not_covered"] += 1
        else:
            continue  # not a requirement row
        counts["total"] += 1
    return counts


def extract_analysis_metrics(report: str) -> tuple[str, int | None, int | None]:
    """Split the machine-readable METRICS line off an AI analysis report.

    Returns (report_without_metrics_line, security_issues, quality_issues);
    the counts are None when the model didn't include the line.
    """
    match = METRICS_LINE_PATTERN.search(report or "")
    if not match:
        return report, None, None
    cleaned = (report[: match.start()] + report[match.end():]).strip()
    return cleaned, int(match.group(1)), int(match.group(2))


def parse_pytest_summary(output: str) -> dict[str, int]:
    """Read passed/failed/error counts from pytest's final summary line."""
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
