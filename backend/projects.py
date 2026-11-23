"""On-disk storage for multi-file projects.

Project IDs and folders:
  "<name>"          -> projects/<name>/                  single-user mode, and older projects
  "<owner>/<name>"  -> projects/.users/<owner>/<name>/   accounts mode: every user has a namespace,
                                                         so names never collide between users
Inside a project folder:
  <any user files and folders>      the project's code (any language)
  requirements.md, traceability.md, analysis.md, documentation.md
                                    workbench artifacts (reserved names)
  project.json                      language, entry file, revision, metadata
  .git/                             optional repository (Version Control)

Every read-modify-write runs under a per-project lock (a thread lock plus an
OS file lock), so concurrent saves, even from several worker processes, can't
interleave, and the revision check and the write happen atomically.
Projects saved by older versions (main.py + tests.py) load unchanged.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager

from backend import config
from backend.executor import SKIP_DIRS, normalize_path
from backend.languages import detect_language, get_language, test_files

try:  # POSIX file locks (Linux/macOS); Windows falls back to the thread lock
    import fcntl
except ImportError:  # pragma: no cover - Windows only
    fcntl = None

ARTIFACTS = {
    "requirements": "requirements.md",
    "traceability": "traceability.md",
    "analysis": "analysis.md",
    "documentation": "documentation.md",
}
RESERVED = set(ARTIFACTS.values()) | {"project.json"}
MAX_FILE_BYTES = 512 * 1024
NAMESPACE_DIR = ".users"
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,63}$")
OWNER_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{3,32}$")

_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_guard = threading.Lock()


class ConflictError(Exception):
    pass


class InvalidProjectId(ValueError):
    pass


# --------------------------------------------------------------------------- #
# IDs and paths
# --------------------------------------------------------------------------- #

def parse_id(project_id: str) -> tuple[str | None, str]:
    """Split and validate a project ID into (owner or None, name)."""
    parts = (project_id or "").strip().split("/")
    if len(parts) == 1 and NAME_PATTERN.match(parts[0]):
        return None, parts[0]
    if len(parts) == 2 and OWNER_PATTERN.match(parts[0]) and NAME_PATTERN.match(parts[1]):
        return parts[0], parts[1]
    raise InvalidProjectId(
        "Invalid project name. Use letters, numbers, spaces, '.', '_' or '-' (max 64)."
    )


def make_id(owner: str | None, name: str) -> str:
    return f"{owner}/{name}" if owner else name


def project_path(project_id: str) -> str:
    owner, name = parse_id(project_id)
    if owner:
        return os.path.join(config.PROJECTS_DIR, NAMESPACE_DIR, owner, name)
    return os.path.join(config.PROJECTS_DIR, name)


def exists(project_id: str) -> bool:
    return os.path.isdir(project_path(project_id))


def list_ids() -> list[str]:
    """Every project: top-level (single-user/older) ones, then each user's namespace."""
    root = config.PROJECTS_DIR
    os.makedirs(root, exist_ok=True)
    ids = [n for n in os.listdir(root) if not n.startswith(".") and os.path.isdir(os.path.join(root, n))]
    namespaces = os.path.join(root, NAMESPACE_DIR)
    if os.path.isdir(namespaces):
        for owner in os.listdir(namespaces):
            owner_dir = os.path.join(namespaces, owner)
            if os.path.isdir(owner_dir) and OWNER_PATTERN.match(owner):
                ids += [f"{owner}/{n}" for n in os.listdir(owner_dir)
                        if not n.startswith(".") and os.path.isdir(os.path.join(owner_dir, n))]
    return sorted(ids, key=str.lower)


def list_names() -> list[str]:  # kept for older callers
    return list_ids()


# --------------------------------------------------------------------------- #
# Locking and atomic writes
# --------------------------------------------------------------------------- #

@contextmanager
def project_lock(project_id: str):
    """Exclusive lock on one project, across threads and processes."""
    with _thread_locks_guard:
        lock = _thread_locks.setdefault(project_id, threading.Lock())
    with lock:
        if fcntl is None:
            yield
            return
        lock_dir = os.path.join(config.PROJECTS_DIR, ".locks")
        os.makedirs(lock_dir, exist_ok=True)
        lock_path = os.path.join(lock_dir, project_id.replace("/", "__") + ".lock")
        with open(lock_path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def _write_atomic(path: str, content: str) -> None:
    """Write via a temp file + rename, so readers never see half-written files."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #

def read_meta(folder: str) -> dict:
    try:
        with open(os.path.join(folder, "project.json"), encoding="utf-8") as handle:
            meta = json.load(handle)
            return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        return {}


def read_user_files(folder: str) -> tuple[dict[str, str], list[str]]:
    """All text files of the project (minus artifacts); also lists skipped files."""
    files: dict[str, str] = {}
    skipped: list[str] = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        rel_root = os.path.relpath(root, folder)
        for name in sorted(names):
            rel = name if rel_root == "." else f"{rel_root.replace(os.sep, '/')}/{name}"
            if rel in RESERVED or name.startswith("."):
                continue  # artifacts and dotfiles (.gitignore etc.) are managed by the workbench
            full = os.path.join(root, name)
            try:
                if os.path.getsize(full) > MAX_FILE_BYTES:
                    skipped.append(rel)
                    continue
                with open(full, encoding="utf-8") as handle:
                    files[rel] = handle.read()
            except (OSError, UnicodeDecodeError):
                skipped.append(rel)  # binary or unreadable
    return files, skipped


def load(project_id: str) -> dict:
    with project_lock(project_id):
        return _load_unlocked(project_id)


def _load_unlocked(project_id: str) -> dict:
    folder = project_path(project_id)
    owner, name = parse_id(project_id)
    meta = read_meta(folder)
    files, skipped = read_user_files(folder)
    language = meta.get("language") or detect_language(files)
    spec = get_language(language)
    entry = meta.get("entry") or (spec.default_entry if spec.default_entry in files else next(
        (p for p in files if p.endswith(spec.extensions) and p not in test_files(files, language)), spec.default_entry
    ))

    artifacts = {}
    for field, filename in ARTIFACTS.items():
        try:
            with open(os.path.join(folder, filename), encoding="utf-8") as handle:
                artifacts[field] = handle.read()
        except OSError:
            artifacts[field] = ""

    tests = test_files(files, language)
    return {
        "project_id": project_id,
        "project_name": name,
        "language": language,
        "entry": entry,
        "files": files,
        "skipped_files": skipped,
        # Single-file fields kept for older clients and scripts.
        "code": files.get(entry, ""),
        "tests": next(iter(tests.values()), ""),
        **artifacts,
        "srs_filename": meta.get("srs_filename", ""),
        "metadata": meta.get("metadata", {}),
        "revision": int(meta.get("revision", 0)),
        "updated_by": meta.get("updated_by", ""),
        "updated_at": meta.get("updated_at"),
    }


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #

def _remove_stale(folder: str, keep: set[str]) -> None:
    current, _ = read_user_files(folder)
    for rel in current:
        if rel not in keep:
            os.remove(os.path.join(folder, *rel.split("/")))
    for root, _dirs, _names in os.walk(folder, topdown=False):
        normalized = root.replace(os.sep, "/")
        if os.path.basename(root) in SKIP_DIRS or "/.git" in normalized:
            continue
        if root != folder and not os.listdir(root):
            os.rmdir(root)


def save(
    project_id: str,
    *,
    files: dict[str, str],
    sync: bool,
    language: str,
    entry: str,
    artifacts: dict[str, str],
    srs_filename: str,
    metadata: dict,
    base_revision: int | None,
    username: str = "",
) -> dict:
    """Write a project atomically with respect to other saves.

    ``sync`` deletes user files that are not in ``files``. ``base_revision`` is
    the revision the client loaded; a mismatch raises ConflictError.
    """
    for rel in files:
        if rel in RESERVED:
            raise ValueError(f"'{rel}' is a reserved workbench file name; rename it.")

    with project_lock(project_id):
        folder = project_path(project_id)
        os.makedirs(folder, exist_ok=True)
        meta = read_meta(folder)
        revision = int(meta.get("revision", 0))
        if base_revision is not None and base_revision != revision:
            who = meta.get("updated_by") or "someone else"
            raise ConflictError(
                f"“{parse_id(project_id)[1]}” was changed by {who} after you opened it "
                f"(revision {revision}, yours {base_revision}). "
                "Re-open the project to get the latest version, then re-apply your changes."
            )

        if sync:
            _remove_stale(folder, set(files))
        saved = []
        for rel, content in files.items():
            _write_atomic(os.path.join(folder, *normalize_path(rel).split("/")), content)
            saved.append(rel)

        for field, filename in ARTIFACTS.items():
            path = os.path.join(folder, filename)
            content = artifacts.get(field, "")
            if content.strip():
                _write_atomic(path, content)
                saved.append(filename)
            elif os.path.exists(path):
                os.remove(path)  # artifact was cleared in the UI

        new_meta = {
            "project_name": parse_id(project_id)[1],
            "language": language,
            "entry": entry,
            "srs_filename": srs_filename,
            "metadata": metadata,
            "revision": revision + 1,
            "updated_by": username,
            "updated_at": time.time(),
        }
        _write_atomic(os.path.join(folder, "project.json"), json.dumps(new_meta, indent=2))
        saved.append("project.json")
        return {"files": saved, "revision": revision + 1}


def delete(project_id: str) -> None:
    def _remove_readonly(func, path, _exc=None):
        os.chmod(path, 0o700)
        func(path)

    with project_lock(project_id):
        shutil.rmtree(project_path(project_id), onexc=_remove_readonly)
