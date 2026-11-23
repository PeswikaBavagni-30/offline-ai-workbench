"""SRS documents: upload + indexing, Q&A (RAG) and requirement extraction."""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.parse
from collections.abc import Iterator

import anyio
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from backend import ai, auth, config, projects, prompts
from backend.chunker import create_chunks
from backend.deps import AiQuota, CurrentUser, charge, visible_projects
from backend.document_parser import SUPPORTED_EXTENSIONS, extract_text
from backend.embedding import create_embeddings
from backend.rag import NO_DOCUMENT_ANSWER, answer_question, build_prompt, retrieve, sources_of
from backend.schemas import ExtractRequirementsRequest, Question
from backend.vector_store import list_sources, replace_document

router = APIRouter(tags=["srs"])

EXTRACT_WINDOW = 8_000
# Windows without any of these words almost never contain requirements; skipping
# them keeps extraction of long documents fast.
REQUIREMENT_HINT = re.compile(
    r"\b(shall|must|should|will|required?|requirements?|REQ[-_ ]?\d+|N?FR[-_ ]?\d+|user stor(?:y|ies))\b",
    re.IGNORECASE,
)
ORIGINAL_ID = re.compile(r"^([A-Z]{1,6}[-_ ]?\d+(?:\.\d+)*)\s*[:.)\-–]\s*(.+)$")
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


# --------------------------------------------------------------------------- #
# Document ownership
# --------------------------------------------------------------------------- #

def document_id(filename: str, user: auth.User | None) -> str:
    """Uploaded documents are private per user in accounts mode."""
    return f"{user.username}/{filename}" if user else filename


def check_document_access(source: str, user: auth.User | None) -> None:
    if not user or not source or source.startswith(f"{user.username}/"):
        return
    for project_id, _role in visible_projects(user):
        if projects.read_meta(projects.project_path(project_id)).get("srs_filename") == source:
            return  # shared through a project the user can see
    raise HTTPException(status_code=404, detail="Document not found.")


def document_text(source: str, user: auth.User | None) -> str:
    check_document_access(source, user)
    parts = [p for p in source.split("/") if p not in ("", ".", "..")]
    path = os.path.join(config.DOCUMENTS_DIR, *parts) if parts else ""
    if not parts or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail=f"Document '{source}' not found. Upload it again.")
    try:
        return extract_text(path).strip()
    except Exception as error:
        raise HTTPException(status_code=422, detail=f"Could not read the document: {error}") from error


# --------------------------------------------------------------------------- #
# Upload and search
# --------------------------------------------------------------------------- #

@router.post("/upload-srs")
def upload_srs(user: CurrentUser, file: UploadFile = File(...)):
    safe_filename = os.path.basename(file.filename or "").strip()
    extension = os.path.splitext(safe_filename)[1].lower()
    if not safe_filename or extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file. Upload one of: {', '.join(SUPPORTED_EXTENSIONS)}",
        )

    doc_id = document_id(safe_filename, user)
    file_path = os.path.join(config.DOCUMENTS_DIR, *doc_id.split("/"))
    os.makedirs(os.path.dirname(file_path), exist_ok=True)

    size = 0
    with open(file_path, "wb") as buffer:
        while block := file.file.read(1024 * 1024):
            size += len(block)
            if size > config.MAX_UPLOAD_BYTES:
                buffer.close()
                os.remove(file_path)
                raise HTTPException(
                    status_code=413,
                    detail=f"File too large (limit {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB).",
                )
            buffer.write(block)

    try:
        text = extract_text(file_path)
    except Exception as error:
        raise HTTPException(status_code=422, detail=f"Could not read the document: {error}") from error

    chunks = create_chunks(text)
    if not chunks:
        raise HTTPException(status_code=422, detail="No text could be extracted (is it a scanned/image-only PDF?).")

    try:
        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), 32):
            embeddings.extend(create_embeddings(chunks[start:start + 32]))
        replace_document(doc_id, chunks, embeddings)
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail=f"Indexing failed (is the embedding model '{config.EMBED_MODEL}' available?): {error}",
        ) from error

    return {"message": "SRS uploaded successfully", "filename": doc_id, "chunks": len(chunks)}


@router.get("/documents")
def documents(user: CurrentUser):
    try:
        sources = list_sources()
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"Vector store unavailable: {error}") from error
    if user:
        sources = [s for s in sources if s.startswith(f"{user.username}/")]
    return {"documents": sources}


def _search_source(data: Question, user: auth.User | None) -> str | None:
    if user and not data.source:
        raise HTTPException(status_code=400, detail="Choose an uploaded SRS document first.")
    check_document_access(data.source, user)
    return data.source or None


@router.post("/ask", dependencies=[AiQuota])
def ask(data: Question, user: CurrentUser):
    source = _search_source(data, user)
    try:
        with ai.llm_slot():
            result = answer_question(data.question, source=source, chat=ai.chat)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail=f"Question answering failed (is Ollama running with '{config.CHAT_MODEL}'?): {error}",
        ) from error
    return {**result, "model": config.CHAT_MODEL}


def _text_stream(chunks: Iterator[str], headers: dict | None = None) -> StreamingResponse:
    return StreamingResponse(
        chunks,
        media_type="text/plain; charset=utf-8",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", **(headers or {})},
    )


@router.post("/stream/ask", dependencies=[AiQuota])
def stream_ask(data: Question, user: CurrentUser):
    source = _search_source(data, user)
    try:
        chunks = retrieve(data.question, source)
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"SRS search failed: {error}") from error
    if not chunks:
        return _text_stream(iter([NO_DOCUMENT_ANSWER]))
    sources = urllib.parse.quote(json.dumps(sources_of(chunks)))
    return _text_stream(
        ai.stream_model(config.CHAT_MODEL, build_prompt(data.question, chunks), think=False),
        headers={"X-Sources": sources},
    )


# --------------------------------------------------------------------------- #
# Requirement extraction (whole documents, with progress)
# --------------------------------------------------------------------------- #

def parse_requirement_line(line: str) -> str | None:
    """Turn one '- requirement' line from the model into clean text (or None)."""
    line = line.strip()
    bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+(.*)$", line)
    if not bullet:
        return None
    text = bullet.group(1).strip().strip("*").strip()
    original = ORIGINAL_ID.match(text)
    if original:
        text = f"{original.group(2).strip()} (SRS {original.group(1)})"
    return text if len(text) > 10 and text.upper() != "NONE" else None


def extraction_windows(text: str) -> tuple[list[str], int, bool]:
    """(windows worth reading, windows skipped, truncated?)"""
    truncated = len(text) > config.EXTRACT_MAX_CHARS
    windows = create_chunks(text[:config.EXTRACT_MAX_CHARS], chunk_size=EXTRACT_WINDOW, overlap=300)
    relevant = [w for w in windows if REQUIREMENT_HINT.search(w)]
    return relevant, len(windows) - len(relevant), truncated


def extraction_events(text: str, cancel: threading.Event | None = None) -> Iterator[dict]:
    """Read the SRS window by window, yielding progress and finally the numbered list."""
    windows, skipped, truncated = extraction_windows(text)
    yield {"type": "start", "windows": len(windows), "skipped": skipped, "truncated": truncated}
    requirements: list[str] = []
    seen: set[str] = set()
    for index, window in enumerate(windows, start=1):
        content = ai.complete(
            config.CHAT_MODEL, prompts.extract_requirements_prompt(window), cancel=cancel, think=False
        )
        for line in THINK_BLOCK.sub("", content).splitlines():
            requirement = parse_requirement_line(line)
            if not requirement:
                continue
            key = re.sub(r"\W+", " ", requirement.lower()).strip()
            if key not in seen:
                seen.add(key)
                requirements.append(requirement)
        yield {"type": "progress", "window": index, "total": len(windows), "found": len(requirements)}
    numbered = [f"REQ-{i:03d}: {text}" for i, text in enumerate(requirements, start=1)]
    yield {"type": "result", "requirements": "\n".join(numbered), "count": len(numbered),
           "truncated": truncated, "skipped_windows": skipped}


def _source_text(data: ExtractRequirementsRequest, user: auth.User | None) -> str:
    text = data.text.strip() or (document_text(data.source, user) if data.source else "")
    if not text:
        raise HTTPException(status_code=400, detail="Provide an uploaded document (source) or SRS text.")
    return text


def _charge_extraction(user: auth.User | None, text: str) -> None:
    windows, _skipped, _truncated = extraction_windows(text)
    charge(user, "ai", max(1, len(windows) // 4))


@router.post("/extract-requirements")
def extract_requirements(data: ExtractRequirementsRequest, user: CurrentUser):
    text = _source_text(data, user)
    _charge_extraction(user, text)
    result: dict = {}
    for event in extraction_events(text):
        if event["type"] == "result":
            result = event
    return {k: v for k, v in result.items() if k != "type"}


@router.post("/stream/extract-requirements")
async def stream_extract_requirements(data: ExtractRequirementsRequest, user: CurrentUser):
    """NDJSON progress events; stops reading (and stops the model) when the client disconnects."""
    text = await anyio.to_thread.run_sync(_source_text, data, user)
    await anyio.to_thread.run_sync(_charge_extraction, user, text)
    cancel = threading.Event()

    async def events():
        iterator = extraction_events(text, cancel)
        try:
            while True:
                event = await anyio.to_thread.run_sync(next, iterator, None, abandon_on_cancel=True)
                if event is None:
                    return
                yield json.dumps(event) + "\n"
        except ai.Cancelled:
            return
        except HTTPException as error:
            yield json.dumps({"type": "error", "detail": str(error.detail)}) + "\n"
        finally:
            cancel.set()

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
