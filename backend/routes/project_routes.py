"""Projects: list, open, save (with conflict detection), delete and sharing."""

import os

from fastapi import APIRouter, HTTPException

from backend import auth, config, projects
from backend.deps import CurrentUser, access_project, require_accounts, valid_project_id, visible_projects
from backend.executor import ProjectFilesError, validate_files
from backend.languages import get_language, source_files
from backend.schemas import MemberRequest, SaveProjectRequest

router = APIRouter(tags=["projects"])


def _summary(project_id: str, role: str, user: auth.User | None) -> dict:
    owner_ns, name = projects.parse_id(project_id)
    owner = (auth.project_owner(project_id) or owner_ns) if user else None
    return {"id": project_id, "name": name, "role": role, "owner": owner,
            "shared": bool(user and owner and owner != user.username)}


@router.get("/projects")
def list_projects(user: CurrentUser):
    visible = visible_projects(user)
    details = [_summary(pid, role, user) for pid, role in visible]
    # "projects" (IDs) is kept for older clients; "details" is what the UI uses.
    return {"projects": [pid for pid, _ in visible], "details": details}


@router.get("/projects/{project_id:path}/members")
def project_members(project_id: str, user: CurrentUser):
    require_accounts()
    pid = access_project(project_id, user)
    return {"members": auth.list_members(pid)}


@router.put("/projects/{project_id:path}/members")
def share_project(project_id: str, data: MemberRequest, user: CurrentUser):
    require_accounts()
    pid = access_project(project_id, user, "owner")
    member = auth.find_user(data.username)
    if member is None:
        raise HTTPException(status_code=404, detail=f"No user named '{data.username}'.")
    if member.id == user.id and data.role != "owner" and auth.owner_count(pid) <= 1:
        raise HTTPException(status_code=400, detail="A project needs at least one owner.")
    auth.set_member(pid, member, data.role)
    return {"members": auth.list_members(pid)}


@router.delete("/projects/{project_id:path}/members/{username}")
def unshare_project(project_id: str, username: str, user: CurrentUser):
    require_accounts()
    leaving = user is not None and username.lower() == user.username.lower()
    pid = access_project(project_id, user, "viewer" if leaving else "owner")
    member = auth.find_user(username)
    if member is None:
        raise HTTPException(status_code=404, detail=f"No user named '{username}'.")
    if auth.project_role(pid, member) == "owner" and auth.owner_count(pid) <= 1:
        raise HTTPException(status_code=400, detail="A project needs at least one owner.")
    auth.remove_member(pid, member)
    return {"members": auth.list_members(pid)}


@router.get("/projects/{project_id:path}")
def load_project(project_id: str, user: CurrentUser):
    pid = access_project(project_id, user)
    data = projects.load(pid)
    role = auth.project_role(pid, user) if user else "owner"
    owner = (auth.project_owner(pid) or projects.parse_id(pid)[0]) if user else None
    return {**data, "role": role, "owner": owner,
            "can_edit": auth.ROLE_RANK[role] >= auth.ROLE_RANK["editor"]}


def _target_project(data: SaveProjectRequest, user: auth.User | None) -> tuple[str, bool]:
    """(project ID to write, does it already exist?) with permission checks."""
    if data.project_id:
        return access_project(data.project_id, user, "editor"), True

    raw_name = (data.project_name or data.filename).strip()
    if raw_name.lower().endswith(".py"):
        raw_name = raw_name[:-3]
    try:
        _owner, name = projects.parse_id(raw_name)
        if _owner is not None:
            raise projects.InvalidProjectId("Project names can't contain '/'.")
    except projects.InvalidProjectId as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    # Accounts mode: new projects live in the user's own namespace, so names never
    # collide with (or reveal) other users' projects.
    pid = valid_project_id(projects.make_id(user.username if user else None, name))
    if not projects.exists(pid):
        return pid, False
    if user is not None:
        role = auth.project_role(pid, user)
        if role is None or auth.ROLE_RANK[role] < auth.ROLE_RANK["editor"]:
            raise HTTPException(status_code=403, detail="You can't edit this project.")
    return pid, True


@router.post("/save-project")
def save_project(data: SaveProjectRequest, user: CurrentUser):
    pid, exists = _target_project(data, user)
    legacy = data.files is None
    try:
        spec = get_language(data.language or "python")
        if legacy:
            files = {"main.py": data.code}
            if data.tests.strip():
                files["tests.py"] = data.tests
        else:
            files = data.files
        files = validate_files(files)
    except (ValueError, ProjectFilesError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    sources = source_files(files, spec.id)
    entry = data.entry if data.entry in files else (
        spec.default_entry if spec.default_entry in files else (sorted(sources)[0] if sources else spec.default_entry)
    )
    try:
        saved = projects.save(
            pid,
            files=files,
            sync=not legacy,
            language=spec.id,
            entry=entry,
            artifacts={"requirements": data.requirements, "traceability": data.traceability,
                       "analysis": data.analysis, "documentation": data.documentation},
            srs_filename=data.srs_filename,
            metadata=data.metadata,
            base_revision=data.base_revision,
            username=user.username if user else "",
        )
    except projects.ConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    folder = projects.project_path(pid)
    if legacy and spec.id == "python":
        requirements_txt = os.path.join(folder, "requirements.txt")
        if not os.path.exists(requirements_txt):
            with open(requirements_txt, "w", encoding="utf-8") as handle:
                handle.write("pytest>=7.0.0\n")
        saved["files"].append("requirements.txt")

    if user is not None and not exists:
        auth.set_member(pid, user, "owner")

    name = projects.parse_id(pid)[1]
    return {
        "message": f"Project '{name}' and engineering artifacts saved successfully",
        "project_id": pid,
        "project_name": name,
        "files": saved["files"],
        "revision": saved["revision"],
    }


@router.delete("/projects/{project_id:path}")
def delete_project(project_id: str, user: CurrentUser):
    pid = access_project(project_id, user, "owner")
    projects.delete(pid)
    if config.accounts_enabled():
        auth.forget_project(pid)
    return {"message": "Project deleted successfully", "project_name": projects.parse_id(pid)[1], "project_id": pid}
