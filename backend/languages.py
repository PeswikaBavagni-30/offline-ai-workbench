"""Supported project languages and their file conventions."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    id: str
    label: str
    extensions: tuple[str, ...]
    default_entry: str
    default_test: str
    test_framework: str


LANGUAGES: dict[str, LanguageSpec] = {
    "python": LanguageSpec("python", "Python", (".py",), "main.py", "test_main.py", "pytest"),
    "javascript": LanguageSpec(
        "javascript", "JavaScript", (".js", ".cjs", ".mjs"), "main.js", "main.test.js", "node:test"
    ),
    "java": LanguageSpec("java", "Java", (".java",), "Main.java", "MainTest.java", "JUnit 5"),
}


def get_language(language: str | None) -> LanguageSpec:
    spec = LANGUAGES.get((language or "python").lower())
    if spec is None:
        raise ValueError(f"Unsupported language '{language}'. Use one of: {', '.join(LANGUAGES)}")
    return spec


def is_code_file(path: str, language: str) -> bool:
    return path.lower().endswith(get_language(language).extensions)


def is_test_file(path: str, language: str) -> bool:
    """True for files that hold tests, following each ecosystem's naming rules."""
    name = os.path.basename(path)
    parts = path.replace("\\", "/").split("/")
    if not is_code_file(path, language):
        return False
    if language == "python":
        return (
            name.startswith("test_")
            or name.endswith("_test.py")
            or name in ("tests.py", "conftest.py")
            or "tests" in parts[:-1]
        )
    if language == "javascript":
        return bool(re.search(r"\.(test|spec)\.[cm]?js$", name)) or any(
            p in ("test", "tests", "__tests__") for p in parts[:-1]
        )
    if language == "java":
        return name.endswith(("Test.java", "Tests.java")) or "/src/test/" in f"/{path}"
    return False


def source_files(files: dict[str, str], language: str) -> dict[str, str]:
    return {p: c for p, c in files.items() if is_code_file(p, language) and not is_test_file(p, language)}


def test_files(files: dict[str, str], language: str) -> dict[str, str]:
    return {p: c for p, c in files.items() if is_test_file(p, language)}


def detect_language(files: dict[str, str]) -> str:
    """Guess a project's language from its file extensions (defaults to Python)."""
    counts: Counter[str] = Counter()
    for path in files:
        for spec in LANGUAGES.values():
            if path.lower().endswith(spec.extensions):
                counts[spec.id] += 1
    return counts.most_common(1)[0][0] if counts else "python"


def java_class_name(path: str, content: str) -> str:
    """Fully qualified class name of a Java source file (handles `package` lines)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    match = re.search(r"^\s*package\s+([\w.]+)\s*;", content, re.MULTILINE)
    return f"{match.group(1)}.{stem}" if match else stem
