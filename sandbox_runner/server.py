"""Sandbox runner: a tiny HTTP service that executes untrusted code.

Runs in its own container (see sandbox_runner/Dockerfile and docker-compose.yml):
no network access except from the backend, read-only root filesystem, tmpfs
work directory, non-root user, dropped capabilities, pids/memory limits, and
optionally the gVisor runtime (runsc) for a user-space kernel.

API (all requests need the header X-Sandbox-Token when SANDBOX_TOKEN is set):
  GET  /health   -> {"status": "ok", "languages": {...}, "runtime": "..."}
  POST /execute  -> body: {"language", "files", "mode", "entry"?, "timeout"?}
"""

from __future__ import annotations

import json
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend import executor

TOKEN = os.getenv("SANDBOX_TOKEN", "")
MAX_BODY = 4 * 1024 * 1024
MAX_PARALLEL = int(os.getenv("SANDBOX_MAX_PARALLEL", "4"))
_slots = threading.BoundedSemaphore(MAX_PARALLEL)


def _runtime() -> str:
    try:
        with open("/proc/version", encoding="utf-8") as handle:
            return "gvisor" if "gVisor" in handle.read() else "runc"
    except OSError:
        return "unknown"


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkbenchSandbox/1.0"

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not TOKEN:
            return True
        return secrets.compare_digest(self.headers.get("X-Sandbox-Token", "").encode(), TOKEN.encode())

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            return self._send(401, {"detail": "invalid sandbox token"})
        if self.path == "/health":
            return self._send(200, {"status": "ok", "languages": executor.available_languages(),
                                    "runtime": _runtime()})
        self._send(404, {"detail": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            return self._send(401, {"detail": "invalid sandbox token"})
        if self.path != "/execute":
            return self._send(404, {"detail": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self._send(413, {"detail": "request body missing or too large"})
        try:
            job = json.loads(self.rfile.read(length))
        except ValueError:
            return self._send(400, {"detail": "invalid JSON"})
        if not _slots.acquire(timeout=30):
            return self._send(503, {"detail": "sandbox busy, try again"})
        try:
            self._send(200, executor.execute(job))
        finally:
            _slots.release()

    def log_message(self, fmt: str, *args) -> None:  # keep logs short, never log code
        print(f"[sandbox] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    port = int(os.getenv("SANDBOX_PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"[sandbox] listening on :{port} (runtime: {_runtime()})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
