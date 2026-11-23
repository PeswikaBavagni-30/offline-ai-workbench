"""Offline AI Workbench API: application setup.

The endpoints live in backend/routes/ (one module per feature); shared access
control, quotas and project permissions are in backend/deps.py, and every LLM
call goes through backend/ai.py.
"""

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import config
from backend.deps import verify_access
from backend.routes import accounts, analysis, autobuild, code, git, project_routes, srs, system

# Re-exported for tests and scripts that import them from here.
from backend.routes.git import parse_porcelain  # noqa: F401
from backend.routes.srs import parse_requirement_line  # noqa: F401
from backend.sandbox import check_security  # noqa: F401

app = FastAPI(
    title="Offline AI Workbench API",
    description="Offline-first AI development suite powered by local Ollama models",
    version="2.1.0",
    dependencies=[Depends(verify_access)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    # Credentials (the HttpOnly session cookie) are only ever sent to the
    # explicitly listed origins above.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Sources", "Retry-After"],
)

for module in (system, accounts, srs, code, analysis, autobuild, project_routes, git):
    app.include_router(module.router)
app.include_router(accounts.users_router)
