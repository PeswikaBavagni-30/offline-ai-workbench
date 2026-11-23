"""User accounts, sessions and project sharing (used when AUTH_MODE=accounts).

Storage is a local SQLite file (AUTH_DB). Passwords are hashed with scrypt
(stdlib), session tokens are random 256-bit values of which only a SHA-256
hash is stored, and project access uses three roles: owner > editor > viewer.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

from backend import config

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]{3,32}$")
MIN_PASSWORD = 8
ROLE_RANK = {"viewer": 1, "editor": 2, "owner": 3}

_lock = threading.Lock()
_initialized_path: str | None = None


@dataclass(frozen=True)
class User:
    id: int
    username: str
    is_admin: bool

    def public(self) -> dict:
        return {"id": self.id, "username": self.username, "is_admin": self.is_admin}


class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS login_failures (
    username TEXT NOT NULL,
    ip TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS login_failures_username ON login_failures (username, at);
CREATE INDEX IF NOT EXISTS login_failures_ip ON login_failures (ip, at);
CREATE TABLE IF NOT EXISTS rate_events (
    key TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_events_key ON rate_events (key, at);
CREATE TABLE IF NOT EXISTS project_members (
    project TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'editor', 'viewer')),
    PRIMARY KEY (project, user_id)
);
"""


@contextmanager
def _db():
    """Open the database (creating the schema on first use for this path)."""
    global _initialized_path
    path = config.AUTH_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        if _initialized_path != path:
            with _lock:
                connection.executescript(SCHEMA)
                _initialized_path = path
        yield connection
        connection.commit()
    finally:
        connection.close()


# --------------------------------------------------------------------------- #
# Passwords and users
# --------------------------------------------------------------------------- #

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(digest.hex(), digest_hex)


_DUMMY_HASH = hash_password("timing-equalizer")


def _user(row: sqlite3.Row | None) -> User | None:
    return User(row["id"], row["username"], bool(row["is_admin"])) if row else None


def user_count() -> int:
    with _db() as db:
        return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def registration_open() -> bool:
    return config.ALLOW_REGISTRATION or user_count() == 0


def create_user(username: str, password: str) -> User:
    username = (username or "").strip()
    if not USERNAME_PATTERN.match(username):
        raise AuthError(400, "Username must be 3–32 characters: letters, numbers, '.', '_' or '-'.")
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(400, f"Password must be at least {MIN_PASSWORD} characters.")
    if not registration_open():
        raise AuthError(403, "Registration is closed on this server. Ask an admin for an account.")
    with _db() as db:
        is_admin = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0  # first user = admin
        try:
            cursor = db.execute(
                "INSERT INTO users (username, password_hash, is_admin, created_at) VALUES (?, ?, ?, ?)",
                (username, hash_password(password), int(is_admin), time.time()),
            )
        except sqlite3.IntegrityError as error:
            raise AuthError(409, "That username is already taken.") from error
        return User(cursor.lastrowid, username, is_admin)


def find_user(username: str) -> User | None:
    with _db() as db:
        return _user(db.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone())


def search_users(query: str, limit: int = 10) -> list[str]:
    with _db() as db:
        rows = db.execute(
            "SELECT username FROM users WHERE username LIKE ? ORDER BY username LIMIT ?",
            (f"%{query.strip()}%", limit),
        ).fetchall()
    return [row["username"] for row in rows]


def authenticate(username: str, password: str, ip: str = "") -> User:
    """Check a password. Failures are counted in the database, per username and
    per client IP, so the lockout survives restarts and works across workers."""
    key = (username or "").strip().lower()
    now = time.time()
    since = now - config.LOGIN_WINDOW_SECONDS
    with _db() as db:
        db.execute("DELETE FROM login_failures WHERE at < ?", (since,))
        by_user = db.execute(
            "SELECT COUNT(*) FROM login_failures WHERE username = ? AND at >= ?", (key, since)
        ).fetchone()[0]
        by_ip = db.execute(
            "SELECT COUNT(*) FROM login_failures WHERE ip = ? AND at >= ?", (ip, since)
        ).fetchone()[0] if ip else 0
        if by_user >= config.LOGIN_MAX_FAILURES or by_ip >= config.LOGIN_MAX_FAILURES_PER_IP:
            raise AuthError(429, "Too many failed attempts. Try again in a few minutes.")
        row = db.execute("SELECT * FROM users WHERE username = ?", (key,)).fetchone()
    # Always run scrypt so response time doesn't reveal whether the user exists.
    valid = verify_password(password or "", row["password_hash"] if row else _DUMMY_HASH)
    if not row or not valid:
        with _db() as db:
            db.execute("INSERT INTO login_failures (username, ip, at) VALUES (?, ?, ?)", (key, ip, now))
        raise AuthError(401, "Wrong username or password.")
    with _db() as db:
        db.execute("DELETE FROM login_failures WHERE username = ?", (key,))
    return _user(row)


# --------------------------------------------------------------------------- #
# Rate limits (per-user quotas)
# --------------------------------------------------------------------------- #

def hit_rate_limit(key: str, limit: int, window_seconds: float, cost: int = 1) -> float | None:
    """Record ``cost`` events for ``key``. Returns None when allowed, or the
    number of seconds to wait when the limit is reached."""
    now = time.time()
    since = now - window_seconds
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")  # check-and-insert atomically across workers
        rows = db.execute(
            "SELECT at FROM rate_events WHERE key = ? AND at >= ? ORDER BY at", (key, since)
        ).fetchall()
        if len(rows) + cost > limit:
            oldest = rows[0]["at"] if rows else now
            return max(1.0, oldest + window_seconds - now)
        db.executemany("INSERT INTO rate_events (key, at) VALUES (?, ?)", [(key, now)] * cost)
        if secrets.randbelow(50) == 0:  # occasional cleanup
            db.execute("DELETE FROM rate_events WHERE at < ?", (now - 86_400,))
    return None


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user: User) -> str:
    token = secrets.token_urlsafe(32)
    with _db() as db:
        db.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (_token_hash(token), user.id, time.time() + config.SESSION_HOURS * 3600),
        )
    return token


def user_for_token(token: str) -> User | None:
    if not token:
        return None
    with _db() as db:
        row = db.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (_token_hash(token), time.time()),
        ).fetchone()
    return _user(row)


def delete_session(token: str) -> None:
    with _db() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# --------------------------------------------------------------------------- #
# Project roles
# --------------------------------------------------------------------------- #

def project_role(project: str, user: User) -> str | None:
    """The user's role on a project. Admins can manage every project."""
    with _db() as db:
        row = db.execute(
            "SELECT role FROM project_members WHERE project = ? AND user_id = ?", (project, user.id)
        ).fetchone()
    if row:
        return row["role"]
    return "owner" if user.is_admin else None


def has_role(project: str, user: User, minimum: str) -> bool:
    role = project_role(project, user)
    return role is not None and ROLE_RANK[role] >= ROLE_RANK[minimum]


def projects_for(user: User) -> dict[str, str]:
    """{project: role} for every project the user is a member of."""
    with _db() as db:
        rows = db.execute("SELECT project, role FROM project_members WHERE user_id = ?", (user.id,)).fetchall()
    return {row["project"]: row["role"] for row in rows}


def project_owner(project: str) -> str | None:
    with _db() as db:
        row = db.execute(
            "SELECT users.username FROM project_members JOIN users ON users.id = project_members.user_id "
            "WHERE project = ? AND role = 'owner' ORDER BY users.id LIMIT 1",
            (project,),
        ).fetchone()
    return row["username"] if row else None


def list_members(project: str) -> list[dict]:
    with _db() as db:
        rows = db.execute(
            "SELECT users.username, project_members.role FROM project_members "
            "JOIN users ON users.id = project_members.user_id WHERE project = ? "
            "ORDER BY CASE role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END, users.username",
            (project,),
        ).fetchall()
    return [{"username": row["username"], "role": row["role"]} for row in rows]


def set_member(project: str, user: User, role: str) -> None:
    if role not in ROLE_RANK:
        raise AuthError(400, "Role must be owner, editor or viewer.")
    with _db() as db:
        db.execute(
            "INSERT INTO project_members (project, user_id, role) VALUES (?, ?, ?) "
            "ON CONFLICT(project, user_id) DO UPDATE SET role = excluded.role",
            (project, user.id, role),
        )


def remove_member(project: str, user: User) -> None:
    with _db() as db:
        db.execute("DELETE FROM project_members WHERE project = ? AND user_id = ?", (project, user.id))


def owner_count(project: str) -> int:
    with _db() as db:
        return db.execute(
            "SELECT COUNT(*) FROM project_members WHERE project = ? AND role = 'owner'", (project,)
        ).fetchone()[0]


def forget_project(project: str) -> None:
    with _db() as db:
        db.execute("DELETE FROM project_members WHERE project = ?", (project,))
