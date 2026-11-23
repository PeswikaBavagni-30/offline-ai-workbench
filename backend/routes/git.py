"""Per-project Git: init, status, commit (as the signed-in user) and log."""

import os
import subprocess

from fastapi import APIRouter, HTTPException

from backend import projects
from backend.deps import CurrentUser, access_project
from backend.schemas import GitCommitRequest, GitInitRequest

router = APIRouter(prefix="/git", tags=["git"])


def run_git(args: list[str], cwd: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check, timeout=30)


def parse_porcelain(output: str) -> dict[str, list[str]]:
    """Parse ``git status --porcelain`` (v1). Column X = index, Y = worktree."""
    modified, untracked, staged = [], [], []
    for line in output.splitlines():
        if len(line) < 4:
            continue
        x, y, path = line[0], line[1], line[3:]
        if " -> " in path:  # rename: "old -> new"
            path = path.split(" -> ", 1)[1]
        path = path.strip('"')
        if x == "?" and y == "?":
            untracked.append(path)
            continue
        if x not in (" ", "?"):
            staged.append(path)
        if y not in (" ", "?"):
            modified.append(path)
    return {"modified": modified, "untracked": untracked, "staged": staged}


@router.post("/init")
def git_init(data: GitInitRequest, user: CurrentUser):
    pid = access_project(data.project_name, user, "editor")
    folder = projects.project_path(pid)
    with projects.project_lock(pid):
        try:
            run_git(["init", "-b", "main"], folder, check=True)
        except subprocess.CalledProcessError:
            try:  # git < 2.28 has no -b
                run_git(["init"], folder, check=True)
            except (subprocess.CalledProcessError, OSError) as error:
                raise HTTPException(status_code=500, detail=f"Git init failed: {error}") from error
        except OSError as error:
            raise HTTPException(status_code=500, detail=f"Git is not installed: {error}") from error

        gitignore = os.path.join(folder, ".gitignore")
        if not os.path.exists(gitignore):
            with open(gitignore, "w", encoding="utf-8") as handle:
                handle.write("__pycache__/\n*.pyc\n.pytest_cache/\n.coverage\nnode_modules/\nout/\n*.class\n.tmp-*\n")
    return {"message": "Git repository initialized successfully", "is_repo": True}


@router.get("/status")
def git_status(project_name: str, user: CurrentUser):
    empty = {"is_repo": False, "message": "Not a git repository", "modified": [],
             "untracked": [], "staged": [], "commits_count": 0, "branch": "none"}
    try:
        pid = access_project(project_name, user)
    except HTTPException as error:
        if error.status_code in (400, 404):
            return {**empty, "message": "Project not saved yet"}
        raise
    folder = projects.project_path(pid)
    if not os.path.exists(os.path.join(folder, ".git")):
        return empty

    status = run_git(["status", "--porcelain"], folder)
    branch = run_git(["branch", "--show-current"], folder).stdout.strip() or "main"
    count = run_git(["rev-list", "--count", "HEAD"], folder)
    commits = int(count.stdout.strip()) if count.returncode == 0 and count.stdout.strip().isdigit() else 0
    return {"is_repo": True, "branch": branch, "commits_count": commits, **parse_porcelain(status.stdout)}


@router.post("/commit")
def git_commit(data: GitCommitRequest, user: CurrentUser):
    pid = access_project(data.project_name, user, "editor")
    folder = projects.project_path(pid)
    if not os.path.exists(os.path.join(folder, ".git")):
        return {"message": "Not a git repository. Initialize git first.", "success": False}

    author = user.username if user else "Offline AI Workbench"
    email = f"{user.username}@workbench.local" if user else "workbench@local"
    with projects.project_lock(pid):  # never commit a half-finished save
        run_git(["add", "-A"], folder)
        commit = run_git(["-c", f"user.name={author}", "-c", f"user.email={email}", "commit", "-m", data.message],
                         folder)
    if commit.returncode != 0:
        output = (commit.stdout + commit.stderr).strip()
        if "nothing to commit" in output:
            return {"message": "Nothing to commit — working tree clean.", "success": False}
        return {"message": output or "Commit failed", "success": False}

    commit_hash = run_git(["rev-parse", "--short", "HEAD"], folder).stdout.strip()
    return {"message": f"Committed [{commit_hash}]: {data.message}", "success": True, "commit_hash": commit_hash}


@router.get("/log")
def git_log(project_name: str, user: CurrentUser):
    try:
        pid = access_project(project_name, user)
    except HTTPException:
        return {"commits": []}
    folder = projects.project_path(pid)
    if not os.path.exists(os.path.join(folder, ".git")):
        return {"commits": []}

    separator = "\x1f"  # unit separator: cannot appear in normal commit messages
    log = run_git(["log", "-n", "20", f"--pretty=format:%h{separator}%s{separator}%an{separator}%cr"], folder)
    commits = []
    for line in log.stdout.splitlines():
        parts = line.split(separator)
        if len(parts) == 4:
            commits.append(dict(zip(("hash", "message", "author", "time"), parts)))
    return {"commits": commits}
