"""Prompt templates for multi-file, multi-language projects.

The model always receives the whole project as ``=====FILE: path=====`` blocks
and answers in the same format, so one change can touch several files.
"""

from __future__ import annotations

import re

from backend.languages import get_language, source_files, test_files

CODE_SYSTEM = (
    "You are a senior software engineer. You answer only with complete files in the "
    "=====FILE: path===== format, with no explanations and no Markdown code fences."
)
TEST_SYSTEM = CODE_SYSTEM

FILE_FORMAT = """Return every file you create or change in exactly this format, and nothing else:

=====FILE: path/to/file.ext=====
<complete file content>
=====FILE: other/file.ext=====
<complete file content>

To delete a file, add a line: =====DELETE: path/to/file.ext=====
Only include files that are new or changed. Always output complete files, never diffs or "..." placeholders."""

CODE_RULES = {
    "python": """- Python 3.12, standard library only, type hints and docstrings.
- Keep modules importable: no input() and no work at import time outside `if __name__ == "__main__":`.
- Raise clear exceptions (ValueError/TypeError) for invalid input.""",
    "javascript": """- Node.js 20, CommonJS modules (`require` / `module.exports`), no npm packages.
- Export the functions/classes other files and tests need via `module.exports`.
- No file-system, network or child_process access. Throw `Error`/`TypeError` for invalid input.""",
    "java": """- Java 21, standard library only, default package (no `package` line), one public class per file named after the file.
- Main.java holds `public static void main(String[] args)`.
- No file-system, network, reflection or process access. Throw IllegalArgumentException for invalid input.""",
}

TEST_RULES = {
    "python": """- Use pytest. Test files are named test_<module>.py and import from the project modules by name
  (e.g. `from main import add`).
- Plain `assert` statements; use `pytest.raises` for expected exceptions.""",
    "javascript": """- Use the built-in runner: `const test = require('node:test');` and `const assert = require('node:assert/strict');`.
- Test files are named <module>.test.js and `require('./<module>')`.
- No external packages.""",
    "java": """- Use JUnit 5: `import org.junit.jupiter.api.Test;` and `import static org.junit.jupiter.api.Assertions.*;`.
- Test classes are named <ClassName>Test (file <ClassName>Test.java), in the default package, not public is fine.
- No external libraries other than JUnit 5.""",
}


def files_block(files: dict[str, str], limit: int = 60_000) -> str:
    """The project as FILE blocks, truncated if it is very large."""
    if not files:
        return "(the project is empty)"
    parts, used = [], 0
    for path in sorted(files):
        block = f"=====FILE: {path}=====\n{files[path].rstrip()}\n"
        if used + len(block) > limit:
            parts.append(f"(… {len(files) - len(parts)} more files omitted because the project is large)")
            break
        parts.append(block)
        used += len(block)
    return "\n".join(parts)


def _label(language: str) -> str:
    return get_language(language).label


# --------------------------------------------------------------------------- #
# Code generation and editing
# --------------------------------------------------------------------------- #

def project_edit_prompt(instruction: str, files: dict[str, str], language: str, entry: str) -> str:
    return f"""
You are editing a {_label(language)} project. The entry point is {entry}.

CURRENT PROJECT:
{files_block(files)}

INSTRUCTION:
{instruction}

Rules:
{CODE_RULES[language]}
- You may create new files (e.g. split code into modules) when it makes the design cleaner.
- Keep existing behaviour that the instruction does not ask you to change.

{FILE_FORMAT}
"""


def code_from_requirements_prompt(requirements: str, instruction: str = "", language: str = "python") -> str:
    spec = get_language(language)
    return f"""
Implement a {spec.label} project that satisfies ALL of these software requirements.

REQUIREMENTS:
{requirements}

ADDITIONAL INSTRUCTION:
{instruction or "None"}

Rules:
{CODE_RULES[language]}
- The entry point is {spec.default_entry}. Split the code into several well-named modules when that is clearer.
- Every function/class comment or docstring lists the requirement IDs it implements, e.g. "Implements: REQ-001, REQ-003".
- Do NOT write tests; they are written separately.

{FILE_FORMAT}
"""


def tests_prompt(files: dict[str, str], language: str, instruction: str = "", requirements: str = "") -> str:
    spec = get_language(language)
    req_block = ""
    if requirements.strip():
        req_block = f"""
REQUIREMENTS (name each test after the requirement it verifies, e.g. test_req_001_adds_numbers,
and mention the requirement ID in the test's comment or docstring):
{requirements}
"""
    return f"""
Write complete {spec.test_framework} unit tests for this {spec.label} project.

PROJECT SOURCE:
{files_block(source_files(files, language) or files)}
{req_block}
ADDITIONAL INSTRUCTION:
{instruction or "None"}

Rules:
{TEST_RULES[language]}
- Test every important function: positive cases, negative cases and edge cases.
- Do not test printed output unless necessary.
- Output only test files.

{FILE_FORMAT}
"""


def fix_prompt(files: dict[str, str], error: str, language: str) -> str:
    return f"""
The following {_label(language)} project fails.

PROJECT:
{files_block(files)}

FAILURE OUTPUT:
{error}

Fix the problem. Usually the bug is in the source code; only change a test if it is clearly wrong
(for example it expects behaviour that contradicts its own description or the requirement).

Rules:
{CODE_RULES[language]}

{FILE_FORMAT}
"""


FILE_MARKER = re.compile(r"^=====\s*(FILE|DELETE):\s*([\w./\-]+)\s*=====\s*$", re.MULTILINE)
FENCE = re.compile(r"^```[\w+-]*\s*\n(.*?)\n?```\s*$", re.DOTALL)


def parse_file_blocks(text: str) -> tuple[dict[str, str], list[str]]:
    """Parse ``=====FILE: path=====`` / ``=====DELETE: path=====`` blocks."""
    text = text or ""
    matches = list(FILE_MARKER.finditer(text))
    files: dict[str, str] = {}
    deleted: list[str] = []
    for index, match in enumerate(matches):
        kind, path = match.group(1), match.group(2).strip().lstrip("./")
        if kind == "DELETE":
            deleted.append(path)
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[match.end():end].strip("\n")
        fenced = FENCE.match(content.strip())
        files[path] = (fenced.group(1) if fenced else content).rstrip() + "\n"
    return files, deleted


def parse_fixed_files(text: str) -> dict[str, str]:
    """Backwards-compatible helper: only the files (no deletions)."""
    return {path: content.rstrip("\n") for path, content in parse_file_blocks(text)[0].items()}


# --------------------------------------------------------------------------- #
# Analysis prompts
# --------------------------------------------------------------------------- #

def traceability_prompt(requirements: str, files: dict[str, str], language: str) -> str:
    sources = source_files(files, language)
    tests = test_files(files, language)
    return f"""
You are a software engineering traceability analyst.

Create a requirement traceability matrix using the following inputs.

REQUIREMENTS:
{requirements}

SOURCE CODE:
{files_block(sources) if sources else "None provided yet"}

TEST CASES:
{files_block(tests) if tests else "None provided yet"}

Return only a Markdown table with these columns:

| Requirement ID | Requirement | Related Code Function | Related Test Case | Coverage Status |

Rules:
- Assign IDs such as REQ-001, REQ-002 if missing.
- Match each requirement to the relevant function (or 'None' if missing); include the file name, e.g. `calc.py: add()`.
- Match each requirement to the relevant test (or 'None' if missing).
- Coverage Status must be exactly one of: Covered (code and test exist),
  Partially Covered (only code exists), Not Covered (no code).
- Do not add explanations outside the table.
"""


def debug_prompt(files: dict[str, str], error: str, language: str) -> str:
    return f"""
You are an expert software debugging assistant.

Analyze the following {_label(language)} project and the error produced while running it.

PROJECT:
{files_block(files)}

ERROR:
{error}

Provide your response in Markdown with exactly these sections:

## Bug
Explain the main problem (name the file and function).

## Cause
Explain why the problem occurs.

## Fix
Show the corrected code in a fenced code block.

## Explanation
Briefly explain what was changed.

Do not discuss unrelated issues.
"""


def documentation_prompt(files: dict[str, str], language: str) -> str:
    return f"""
You are a senior software documentation engineer.

Generate clear technical documentation for the following {_label(language)} project.

PROJECT:
{files_block(source_files(files, language) or files)}

Create documentation with exactly these sections:

# Project Overview
Briefly explain what the project does and how its files fit together.

# Modules and Functions
For every file and its important functions/classes include:
- Name
- Purpose
- Parameters
- Return value
- Important behavior

# Usage
Explain how to run and use the code. Include a small example where appropriate.

# Implementation Details
Explain the important logic used by the code.

# Notes
Mention important assumptions, limitations, or edge cases.

Rules:
- Use Markdown.
- Keep the documentation technically accurate.
- Do not invent functionality that does not exist in the code.
"""


def analysis_prompt(files: dict[str, str], language: str) -> str:
    return f"""
You are a senior software security and code quality analyst.

Perform a thorough code review and security analysis on the following {_label(language)} project:

PROJECT:
{files_block(source_files(files, language) or files)}

Provide an analysis report with exactly these sections:

# Code Quality & Maintainability
- Structure, readability, naming conventions and how the files are organised
- Modularity and cyclomatic complexity
- Error handling completeness

# Security & Vulnerability Analysis
- Injection or input validation risks
- Resource leaks or unsafe operations
- Authentication or authorization considerations if applicable

# Performance & Optimization
- Time and space complexity evaluation
- Potential bottlenecks or redundant operations

# Recommended Improvements
- Concrete actionable suggestions (name the file) with snippet examples where appropriate

Rules:
- Use Markdown.
- Be constructive, precise, and technically grounded.
- Do not invent non-existent issues.
- The very last line must be exactly in this format, counting only real issues you listed:
METRICS: security_issues=<number>; quality_issues=<number>
"""


def extract_requirements_prompt(text: str) -> str:
    return f"""
Read this excerpt of a Software Requirements Specification (SRS) and list every
software requirement it states (functional and non-functional).

SRS EXCERPT:
{text}

Rules:
- One requirement per line, each line starting with "- ".
- Rewrite each as a short, testable "The system shall ..." sentence.
- Keep original IDs if the document has them, e.g. "- FR-3: The system shall ...".
- Skip headings, glossary entries, background and anything that is not a requirement.
- If the excerpt contains no requirements, answer exactly: NONE
"""
