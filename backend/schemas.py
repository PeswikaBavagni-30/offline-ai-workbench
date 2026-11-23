"""Request bodies for the API.

Every project-shaped request accepts either ``files`` (multi-file projects) or
the legacy single-file ``code`` / ``tests`` fields, converted by ``legacy_files``.
"""

from __future__ import annotations

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.executor import ProjectFilesError, normalize_path, validate_files
from backend.languages import get_language, source_files


class OptionalProject(BaseModel):
    """A project sent by the client: either ``files`` or (legacy) a single ``code``."""

    code: str = ""
    files: dict[str, str] = Field(default_factory=dict)
    language: str = "python"
    entry: str = ""

    def legacy_files(self, spec) -> dict[str, str]:
        return {spec.default_entry: self.code} if self.code.strip() else {}

    def resolve(self) -> tuple[dict[str, str], str, str]:
        """Validated (files, language, entry)."""
        try:
            spec = get_language(self.language)
            files = validate_files(dict(self.files) if self.files else self.legacy_files(spec))
            entry = normalize_path(self.entry) if self.entry else ""
        except (ValueError, ProjectFilesError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        if not entry or entry not in files:
            sources = source_files(files, spec.id)
            entry = spec.default_entry if spec.default_entry in files or not sources else sorted(sources)[0]
        return files, spec.id, entry


class ProjectPayload(OptionalProject):
    @model_validator(mode="after")
    def _has_code(self):
        if not self.code.strip() and not any(content.strip() for content in self.files.values()):
            raise ValueError("Provide the project's code (code or files).")
        return self


class Question(BaseModel):
    question: str = Field(min_length=1)
    source: str = ""  # optional: restrict the search to one uploaded document


class CodeRequest(OptionalProject):
    instruction: str = Field(min_length=1)


class RunCodeRequest(ProjectPayload):
    pass


class TestGenerationRequest(ProjectPayload):
    instruction: str = ""
    requirements: str = ""


class TestExecutionRequest(ProjectPayload):
    tests: str = ""  # legacy single test file

    def legacy_files(self, spec) -> dict[str, str]:
        files = super().legacy_files(spec)
        if self.tests.strip():
            files[spec.default_test] = self.tests
        return files

    @model_validator(mode="after")
    def _has_tests(self):
        if not self.files and not self.tests.strip():
            raise ValueError("Provide the tests (tests or files).")
        return self


class TraceabilityRequest(OptionalProject):
    requirements: str = Field(min_length=1)
    tests: str = ""

    def legacy_files(self, spec) -> dict[str, str]:
        files = super().legacy_files(spec)
        if self.tests.strip():
            files[spec.default_test] = self.tests
        return files


class DebugRequest(ProjectPayload):
    error: str = Field(min_length=1)


class DocumentationRequest(ProjectPayload):
    pass


class AnalysisRequest(ProjectPayload):
    pass


class FixCodeRequest(ProjectPayload):
    error: str = Field(min_length=1)
    tests: str = ""

    def legacy_files(self, spec) -> dict[str, str]:
        files = super().legacy_files(spec)
        if self.tests.strip():
            files[spec.default_test] = self.tests
        return files


class FullAnalysisRequest(ProjectPayload):
    tests: str = ""
    requirements: str = ""
    instruction: str = ""

    def legacy_files(self, spec) -> dict[str, str]:
        files = super().legacy_files(spec)
        if self.tests.strip():
            files[spec.default_test] = self.tests
        return files


class ExtractRequirementsRequest(BaseModel):
    source: str = ""  # an uploaded document's id
    text: str = ""    # or raw SRS text


class AutoBuildRequest(BaseModel):
    requirements: str = Field(min_length=1)
    instruction: str = ""
    language: str = "python"
    max_fix_attempts: int = Field(default=2, ge=0, le=5)


class SaveProjectRequest(BaseModel):
    project_id: str = ""      # set when saving an existing (possibly shared) project
    project_name: str = ""
    filename: str = ""
    language: str = ""
    entry: str = ""
    files: dict[str, str] | None = None
    code: str = ""   # legacy
    tests: str = ""  # legacy
    requirements: str = ""
    traceability: str = ""
    analysis: str = ""
    documentation: str = ""
    srs_filename: str = ""
    metadata: dict = Field(default_factory=dict)
    base_revision: int | None = None


class GitInitRequest(BaseModel):
    project_name: str = Field(min_length=1)


class GitCommitRequest(BaseModel):
    project_name: str = Field(min_length=1)
    message: str = Field(min_length=1)


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class MemberRequest(BaseModel):
    username: str = Field(min_length=1)
    role: str = Field(pattern="^(owner|editor|viewer)$")
