"""Shared request dependencies: authentication, CSRF, quotas, project access, execution."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from backend import auth, config, projects, runner_client

PUBLIC_PATHS = {"/", "/health"}
AUTH_PATHS = {"/auth/config", "/auth/login", "/auth/register"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_NOTE = (
    "Code is checked statically and runs with process isolation and resource limits"
    " (inside the sandbox container when SANDBOX_URL is set)."
)


# --------------------------------------------------------------------------- #
# Authentication
# --------------------------------------------------------------------------- #

def session_token(request: Request) -> str:
    """The HttpOnly session cookie (browsers) or a Bearer token (scripts)."""
    cookie = request.cookies.get(config.COOKIE_NAME, "")
    if cookie:
        return cookie
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header.lower().startswith("bearer ") else ""


def verify_access(request: Request) -> None:
    """Global dependency: optional API key, CSRF guard and sign-in (AUTH_MODE=accounts)."""
    path = request.url.path
    request.state.user = None
    if config.API_KEY and path not in PUBLIC_PATHS:
        provided = request.headers.get("x-api-key", "")
        if not secrets.compare_digest(provided.encode(), config.API_KEY.encode()):
            raise HTTPException(status_code=401, detail="Missing or invalid API key (X-API-Key header).")
    if not config.accounts_enabled():
        return
    # CSRF: a custom header can't be sent cross-site without a CORS preflight,
    # which only ALLOWED_ORIGINS pass. Required on every state-changing request.
    if request.method not in SAFE_METHODS and request.headers.get(config.CSRF_HEADER) != config.CSRF_VALUE:
        raise HTTPException(status_code=403, detail="Missing X-Requested-With header (CSRF protection).")
    token = session_token(request)
    request.state.user = auth.user_for_token(token) if token else None
    if request.state.user is None and path not in PUBLIC_PATHS | AUTH_PATHS:
        raise HTTPException(status_code=401, detail="Please sign in.")


def current_user(request: Request) -> auth.User | None:
    return getattr(request.state, "user", None)


CurrentUser = Annotated[auth.User | None, Depends(current_user)]


def require_accounts() -> None:
    if not config.accounts_enabled():
        raise HTTPException(status_code=404, detail="Accounts are disabled (AUTH_MODE=none).")


# --------------------------------------------------------------------------- #
# Quotas (accounts mode)
# --------------------------------------------------------------------------- #

def charge(user: auth.User | None, kind: str, cost: int = 1) -> None:
    """Count ``cost`` AI requests or code runs against the user's quota."""
    if user is None or cost <= 0:
        return
    limit, window, label = {
        "ai": (config.AI_REQUESTS_PER_HOUR, 3600, "AI requests per hour"),
        "run": (config.RUNS_PER_MINUTE, 60, "code runs per minute"),
    }[kind]
    wait = auth.hit_rate_limit(f"{kind}:{user.id}", limit, window, cost)
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail=f"Quota reached ({limit} {label}). Try again in {int(wait) + 1} s.",
            headers={"Retry-After": str(int(wait) + 1)},
        )


def ai_quota(user: CurrentUser) -> None:
    charge(user, "ai")


def run_quota(user: CurrentUser) -> None:
    charge(user, "run")


AiQuota = Depends(ai_quota)
RunQuota = Depends(run_quota)


# --------------------------------------------------------------------------- #
# Code execution
# --------------------------------------------------------------------------- #

def require_code_execution() -> None:
    if not config.ENABLE_CODE_EXECUTION:
        raise HTTPException(
            status_code=403,
            detail="Code execution is disabled on this server (ENABLE_CODE_EXECUTION=false).",
        )


def execute(files: dict[str, str], language: str, mode: str, entry: str) -> dict:
    result = runner_client.execute({"language": language, "files": files, "mode": mode, "entry": entry})
    result["security_note"] = SECURITY_NOTE
    return result


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #

def valid_project_id(project_id: str) -> str:
    try:
        owner, name = projects.parse_id(project_id)
    except projects.InvalidProjectId as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return projects.make_id(owner, name)


def access_project(project_id: str, user: auth.User | None, minimum: str = "viewer") -> str:
    """ID of an existing project the user may access with at least ``minimum`` role.

    Projects the user can't see answer 404 (not 403), so their existence isn't revealed.
    """
    pid = valid_project_id(project_id)
    if not projects.exists(pid):
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    if user is not None:
        role = auth.project_role(pid, user)
        if role is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        if auth.ROLE_RANK[role] < auth.ROLE_RANK[minimum]:
            raise HTTPException(status_code=403, detail=f"You need {minimum} access to this project (you are {role}).")
    return pid


def visible_projects(user: auth.User | None) -> list[tuple[str, str]]:
    """[(project_id, role)] the user can see."""
    ids = projects.list_ids()
    if user is None:
        return [(pid, "owner") for pid in ids]
    member = auth.projects_for(user)
    if user.is_admin:
        return [(pid, member.get(pid, "owner")) for pid in ids]
    return [(pid, member[pid]) for pid in ids if pid in member]
