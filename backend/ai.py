"""Every call to the local LLMs goes through this module.

* ``chat`` is the single seam to Ollama; tests patch ``backend.ai.chat``.
* A semaphore limits how many requests Ollama works on at once (LLM_CONCURRENCY);
  other requests wait in line instead of overloading the model server.
* Long calls can be cancelled: when a cancel event is passed, the answer is
  streamed and the stream is closed as soon as the event is set (the client
  disconnected or pressed Stop), which makes Ollama stop generating.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException

from backend import config, prompts
from backend.executor import ProjectFilesError, normalize_path
from backend.llm import ollama_client
from backend.projects import RESERVED


def chat(**kwargs):
    """The one place that talks to Ollama (patched in tests)."""
    return ollama_client.chat(**kwargs)


class Cancelled(Exception):
    """The request was cancelled by the client."""


_slots = threading.BoundedSemaphore(config.LLM_CONCURRENCY)


@contextmanager
def llm_slot():
    """Wait for a free model slot (requests queue up instead of piling onto Ollama)."""
    if not _slots.acquire(timeout=config.LLM_QUEUE_TIMEOUT):
        raise HTTPException(status_code=503, detail="The local AI is busy with other requests. Try again shortly.")
    try:
        yield
    finally:
        _slots.release()


def _messages(prompt: str, system: str | None) -> list[dict]:
    messages = [{"role": "system", "content": system}] if system else []
    return messages + [{"role": "user", "content": prompt}]


def _close(stream) -> None:
    close = getattr(stream, "close", None)
    if callable(close):
        close()


def complete(model: str, prompt: str, system: str | None = None,
             cancel: threading.Event | None = None, **options) -> str:
    """Full answer from ``model``. Raises HTTPException(503) if Ollama fails, Cancelled if cancelled."""
    with llm_slot():
        try:
            if cancel is None:
                response = chat(model=model, messages=_messages(prompt, system), **options)
                return (response.message.content or "").strip()
            if cancel.is_set():
                raise Cancelled()
            stream = chat(model=model, messages=_messages(prompt, system), stream=True, **options)
            if hasattr(stream, "message"):  # a client that ignored stream=True
                return (stream.message.content or "").strip()
            parts: list[str] = []
            try:
                for part in stream:
                    if cancel.is_set():
                        raise Cancelled()
                    parts.append(part.message.content or "")
            finally:
                _close(stream)
            return "".join(parts).strip()
        except (Cancelled, HTTPException):
            raise
        except Exception as error:
            raise HTTPException(status_code=503, detail=f"Local AI model '{model}' is unavailable: {error}") from error


def ask_code_model(prompt: str, system: str | None = None, cancel: threading.Event | None = None) -> str:
    return complete(config.CODE_MODEL, prompt, system, cancel)


def stream_model(model: str, prompt: str, system: str | None = None, **options) -> Iterator[str]:
    """Yield the answer piece by piece. When the client disconnects, the generator
    is closed and the Ollama stream with it."""
    try:
        with llm_slot():
            stream = chat(model=model, messages=_messages(prompt, system), stream=True, **options)
            try:
                for part in stream:
                    text = part.message.content or ""
                    if text:
                        yield text
            finally:
                _close(stream)
    except HTTPException as error:
        yield f"\n\n> ⚠️ {error.detail}"
    except Exception as error:
        yield f"\n\n> ⚠️ Local AI model '{model}' failed: {error}"


def clean_code(code: str) -> str:
    """Strip Markdown code fences that models sometimes add anyway."""
    code = code.strip()
    fenced = re.search(r"```[a-zA-Z0-9_+-]*\n(.*?)```", code, re.DOTALL)
    return fenced.group(1).strip() if fenced else code


def ask_for_files(prompt: str, fallback_path: str,
                  cancel: threading.Event | None = None) -> tuple[dict[str, str], list[str]]:
    """Ask the code model for FILE blocks. Unformatted answers go to ``fallback_path``."""
    raw = ask_code_model(prompt, system=prompts.CODE_SYSTEM, cancel=cancel)
    files, deleted = prompts.parse_file_blocks(raw)
    if not files and not deleted:
        code = clean_code(raw)
        files = {fallback_path: code + "\n"} if code else {}
    valid: dict[str, str] = {}
    for path, content in files.items():
        try:
            path = normalize_path(path)
        except ProjectFilesError:
            continue
        if path not in RESERVED:
            valid[path] = content
    clean_deleted = []
    for path in deleted:
        try:
            clean_deleted.append(normalize_path(path))
        except ProjectFilesError:
            continue
    return valid, clean_deleted
