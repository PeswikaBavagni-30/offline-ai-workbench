# CLAUDE.md

Guidance for AI coding agents (and new developers) working in this repository.

## What this project is

**Offline AI Workbench** is a self-hosted, AI-assisted software engineering workbench. A user uploads a
Software Requirements Specification (SRS), and **local LLMs served by Ollama** help go from requirements to a
tested, traceable, documented project. Core promise: **no cloud AI. All inference runs on the user's machine
or server.**

Main flows:
- **Auto Build** (`POST /auto-build`, NDJSON stream): requirements → code → tests → run → AI fix loop →
  traceability matrix.
- **Code Studio**: multi-file projects (Python / JavaScript / Java). The AI edits the whole project; changes are
  reviewed as diffs in the UI before being applied.
- **SRS**: upload (PDF/MD/TXT) → chunks → embeddings in ChromaDB → RAG Q&A and requirement extraction.
- **Quality**: code review, documentation, debugger, full analysis report (PDF/Markdown export).
- **Teams** (optional): accounts, project sharing with roles, per-project Git.
- **Sandbox**: all user/AI code runs in a separate locked-down container (`sandbox_runner/`).

In production one site serves everything: **Caddy** serves the built frontend (`frontend/dist`) and proxies
`/api/*` to the FastAPI backend. Ollama and the sandbox runner are internal services; the runner has no
internet access.

## Project history: where it started and what changed

Knowing this history explains why some code looks the way it does (for example the legacy `code` / `tests`
request fields).

### The original version (commit `cf21929`, "Prepare application for deployment")

A single-user, Python-only prototype:
- **Backend:** one ~1,100-line `backend/main.py` with every endpoint and every prompt inline. Small helper
  modules handled the SRS pipeline (fixed 1,000-character chunks, one shared ChromaDB collection).
- **Frontend:** one ~1,700-line `App.tsx` with six tabs (Code, Tests, AI Debugger, SRS, Quality & Docs, Git).
  The UI was mostly black and white, used an ASCII-art report popup, and loaded Monaco and Google Fonts from
  the internet.
- **Projects:** exactly one `main.py` plus one `tests.py` per project.
- **Code execution:** ran inside the API process's machine via `subprocess`, protected only by a regex
  blacklist.

Main problems found in the review:
- **Security:**
  - The regex "sandbox" was easy to bypass (for example `__import__("o"+"s")`).
  - There was no authentication at all.
  - Port 8000 was exposed publicly.
  - An empty project name made Git commands run in the app's own folder.
- **Misleading report metrics:**
  - "Coverage" was really the test pass rate (and showed 100% when there were no tests).
  - Security and quality counts came from keyword-searching the AI's text.
  - "Partially Covered" and "Not Covered" were counted as "Covered".
- **Bugs:**
  - Re-uploading a PDF failed (duplicate ChromaDB IDs).
  - Git status cut the first letter off file names.
  - Errors returned HTTP 200, so the UI could put `undefined` into the editor.
  - stdout was hidden when a program crashed.
  - The test time was always 0s.
  - `options={"think": False}` had no effect.
- **Dead code:** five broken manual scripts in `backend/test_*.py`.

### Round 1: bug fixes and hardening
- AST-based security checks plus kernel resource limits (`sandbox.py`). Optional `API_KEY`.
  `ENABLE_CODE_EXECUTION` kill switch. Port 8000 bound to localhost, container capabilities dropped.
- Real metrics (`metrics.py`): pytest-cov line coverage, a separate pass rate, row-by-row traceability
  parsing, and a machine-readable `METRICS:` line from the AI review.
- Proper HTTP error codes, Git always scoped to a project, the porcelain parser fixed, re-upload replaces the
  old version, per-document search, settings centralised in `config.py`, and real tests replacing the scripts.

### Phase 1: new features and the UI redesign
- **Auto Build** pipeline with a self-repair loop. **Requirement extraction** from the SRS.
- **Streaming** AI output (`/stream/*`), **diff review** (accept/reject) for AI code changes, Markdown
  rendering, and **report export** (Markdown, print to PDF).
- The frontend was split into `views/`, `components/` and `lib/`, with a new dark design system (`index.css`
  tokens), a status panel, toasts and a settings dialog.
- Monaco is bundled locally and Google Fonts were removed, so the app really works offline.
- Prompts were moved into `prompts.py`.

### Phase 2: multi-file, multi-language, teams and a sandbox container
- Projects became **file maps** in Python, JavaScript or Java (`languages.py`, `executor.py`, `projects.py`),
  with a file tree IDE and AI edits that can touch several files (the `=====FILE: path=====` format).
  Old projects still load.
- **Accounts** (`auth.py`, `AUTH_MODE=accounts`): scrypt passwords, sessions, owner/editor/viewer roles,
  sharing, edit-conflict detection (`base_revision`), private SRS documents, Git commits credited to the
  user.
- **Sandbox container** (`sandbox_runner/`): all code runs in a network-isolated, read-only, non-root
  container, optionally under gVisor (`SANDBOX_RUNTIME=runsc`). The backend reaches it through
  `runner_client.py`.

### Phase 3: hardening for real multi-user use
- **Atomic saves:** every project read-modify-write runs under a per-project lock (thread lock + `fcntl`
  file lock, so it also works across worker processes), and files are written via temp file + rename.
- **AI queue and cancellation** (`backend/ai.py`): a semaphore (`LLM_CONCURRENCY`) makes requests wait in
  line instead of piling onto Ollama. Auto Build and extraction are async: when the client disconnects or
  presses Stop, the in-flight Ollama stream is closed and no further steps run.
- **Brute-force protection in SQLite:** login failures are stored per username and per IP, so they survive
  restarts and are shared by all workers.
- **Per-user namespaces:** in accounts mode, projects live at `projects/.users/<owner>/<name>` with the ID
  `owner/name`. Names never collide, and other users' projects answer 404.
- **HttpOnly session cookie** instead of a token in `localStorage`, plus a CSRF guard (the
  `X-Requested-With: workbench` header on every state-changing request). The frontend talks to `/api` on its
  own site: the Vite dev proxy in development, Caddy in production. Caddy also sends a strict
  Content-Security-Policy.
- **Sandbox required for teams:** in accounts mode code only runs in the sandbox container (unless
  `ALLOW_PROCESS_SANDBOX=true`). Node always runs programs under its permission model (no file writes, no
  child processes, no `eval`).
- **`main.py` split** into `routes/`, `deps.py`, `ai.py` and `schemas.py`.
- **Whole-document extraction** (up to `EXTRACT_MAX_CHARS`, skipping sections without requirement
  language) with live progress, and **per-user quotas** for AI requests and code runs.

### Phase 4: onboarding and UI polish
- **Beginner-friendly UI:** a Getting started page (`views/HomeView.tsx`, the default view) with 3 steps and a "Try an example" button; the sidebar follows the workflow (1 Describe, 2 Build, 3 Review) with a one-line hint per page; dark theme with a green accent, sans-serif text and monospace only for code.

### Current status (keep this up to date)
- **Tests:** 132 backend tests pass (`test_javascript_run_and_tests` fails on Windows with local Node), and the frontend lints and builds cleanly.
- **Verified in a browser:**
  - against a **scripted fake LLM**, through real Caddy (CSP active, no violations)
  - with the real sandbox container image
  - in accounts mode with two users
- **Not yet verified:**
  - against real Ollama models end-to-end
  - Java tests (JUnit) actually executed
  - gVisor
  - a full `docker compose up` (the compose plugin was not available)
- **Known gaps:** no password reset or admin UI, no Java coverage, and JavaScript coverage only inside the
  sandbox container.

## Stack

- **Backend:** Python 3.12, FastAPI, `ollama` client, ChromaDB, PyMuPDF, SQLite (stdlib), pytest + pytest-cov.
- **Frontend:** React 19 + TypeScript + Vite, `@monaco-editor/react` (Monaco **bundled locally**, never from a
  CDN), `react-markdown` + `remark-gfm`, `lucide-react`. Plain CSS (no Tailwind).
- **Deploy:** Docker Compose with `caddy` (frontend + `/api` proxy + CSP), `backend`, `runner` (sandbox),
  `ollama` and `model-puller`. See `DEPLOYMENT.md`.

## Commands

```bash
# Backend (from repo root)
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload            # http://127.0.0.1:8000, docs at /docs
pytest                                        # all backend tests (pytest.ini sets testpaths/pythonpath)
pytest tests/test_multilang.py -q             # one file

# Frontend
cd frontend
npm install
npm run dev                                   # http://localhost:5173; /api is proxied to VITE_PROXY_TARGET
                                              # (default http://127.0.0.1:8000)
npm run lint                                  # must be clean (0 errors, 0 warnings)
npm run build                                 # tsc -b + vite build -> frontend/dist (served by Caddy)

# Full stack (needs SANDBOX_TOKEN in .env; build the frontend first)
docker compose up --build -d

# Sandbox runner image (built from the repo root)
docker build -f sandbox_runner/Dockerfile -t offline-ai-runner .
```

The full test suite must pass and the frontend must lint and build cleanly before you hand work back.

## Repository map

```
backend/
  main.py            App setup only: CORS, the global verify_access dependency, router registration.
  routes/            One module per feature: system (/, /health), accounts (/auth/*, /users), srs,
                     code (generate/run/tests/fix), analysis (review, docs, traceability, full analysis),
                     autobuild (async NDJSON pipeline), project_routes, git.
  deps.py            verify_access (cookie/Bearer, CSRF, API key), current_user, quotas (charge, AiQuota,
                     RunQuota), access_project / visible_projects, execute().
  ai.py              The ONLY way to call the LLM: chat (test seam), llm_slot queue, complete (cancellable),
                     ask_code_model, stream_model, ask_for_files.
  schemas.py         Pydantic request models (OptionalProject / ProjectPayload with legacy_files()).
  config.py          Every environment variable, read once. Add new settings here.
  prompts.py         Every LLM prompt + parse_file_blocks() for the =====FILE: path===== answer format.
  languages.py       Language specs and test-file naming rules (python / javascript / java).
  executor.py        execute(job): writes files to a temp dir and runs/tests them per language.
  sandbox.py         Static security checks (AST for Python, regex for JS/Java) + run_process() with rlimits.
  runner_client.py   Routes jobs to executor (local) or the runner container (SANDBOX_URL).
  auth.py            Users, scrypt passwords, sessions, login_failures, rate_events, project roles (SQLite).
  projects.py        Multi-file storage, project IDs/namespaces, project_lock, atomic writes, conflicts.
  metrics.py         Deterministic parsing for reports (traceability rows, METRICS line, requirement count).
  rag.py, vector_store.py, embedding.py, chunker.py, document_parser.py, llm.py   SRS pipeline.
sandbox_runner/
  server.py          Stdlib HTTP service: GET /health, POST /execute (X-Sandbox-Token).
  Dockerfile         python + nodejs + JDK + JUnit jar (sha1-verified). Copies only the 5 executor modules.
frontend/src/
  App.tsx            State container: workspace, auth gate, projects, git, health, diff review, toasts.
  types.ts           Workspace, PendingChange, Health, … (the frontend's data model).
  lib/api.ts         apiFetch/postJson/streamText/streamEvents; cookie session (credentials: "include"),
                     X-Requested-With header, optional API key; 401 → UNAUTHORIZED_EVENT.
  lib/extract.ts, lib/useExtraction.ts   Streaming requirement extraction with progress and Stop.
  lib/project.ts     Mirrors backend/languages.py rules (isTestFile …), payload(ws), applyChange, pathError.
  lib/workbench.ts   React context type + useWorkbench().
  lib/monaco.ts      Local Monaco setup (workers, python/javascript/java/markdown), editor theme.
  views/             One file per page: AutoBuild, Code, Tests, Debug, Requirements, Quality, Git, Report.
  components/        Sidebar, TopBar, StatusPanel, FileTree, CodeEditor, DiffReview, LoginScreen,
                     ShareDialog, SettingsModal, Markdown, Toasts, ui.tsx (Button, Card, Pill, Stat, …).
tests/               pytest suite (API, security, multilang, projects, accounts, concurrency, runner,
                     auto-build, metrics).
```

## Key concepts and conventions

### Projects are file maps
- A project is `{files: {path: content}, language, entry}`. Every AI and execution endpoint accepts this
  shape (`OptionalProject` / `ProjectPayload` in `schemas.py`). They also accept the **legacy** single-file
  shape (`code`, `tests`), which is converted with `legacy_files()`. Keep both working; older tests rely on it.
- Paths must pass `executor.normalize_path()`: relative, no `..`, no leading `/`, no dotfiles. The frontend's
  `pathError()` mirrors these rules. **Change both together.**
- Reserved names at the project root (`project.json`, `requirements.md`, `traceability.md`, `analysis.md`,
  `documentation.md`) hold workbench artifacts and cannot be user files.
- On disk (`PROJECTS_DIR`, default `projects/`):
  - `projects/<name>/`: single-user mode and older projects.
  - `projects/.users/<owner>/<name>/`: accounts mode.
  - `projects/.locks/`: lock files.
- Accounts, sessions, login failures and quota events live in SQLite at `AUTH_DB` (default
  `data/workbench.db`, git-ignored).
- Test-file detection lives in `backend/languages.py` **and** `frontend/src/lib/project.ts`. Keep them in sync.

### LLM answers use FILE blocks
- Code-producing prompts ask for `=====FILE: path=====` blocks (and `=====DELETE: path=====`). Parse them with
  `ask_for_files()` / `prompts.parse_file_blocks()`; never trust raw model text as a path.
- Endpoints return **only changed files** (`files`) plus `deleted`. The UI merges them with `applyChange()`
  after the user accepts the diff.
- Analysis prompts end with `METRICS: security_issues=N; quality_issues=M`, which is parsed by
  `extract_analysis_metrics()`.

### All LLM calls go through `backend/ai.py` (tests patch `backend.ai.chat`)
- `ai.chat` is the single seam to Ollama. **Call the model only through `ai.complete`,
  `ai.ask_code_model`, `ai.stream_model` or `ai.ask_for_files`** (reference them as `ai.<name>` so patches
  apply). Never call `ollama_client.chat` directly: you'd bypass the queue, cancellation and the test mocks.
- Embedding/vector calls in routes are patched as `backend.routes.srs.create_embeddings` /
  `backend.routes.srs.replace_document`.
- Long-running endpoints (Auto Build, streaming extraction) are `async`. They run blocking work with
  `anyio.to_thread.run_sync(..., abandon_on_cancel=True)` and pass a `threading.Event` as `cancel`, which
  they set in `finally`. Keep that pattern when adding long jobs.
- Tests that touch storage must monkeypatch `config.PROJECTS_DIR`, `config.AUTH_DB`, `config.DOCUMENTS_DIR`
  or the vector store to temp paths. **Never write into the real `projects/`, `data/` or `chroma_db/`.**

### Execution and security
- Never run user code in the API process. Go through `runner_client.execute()`, which uses the local
  `executor` or the runner container.
- `executor.py`, `sandbox.py`, `languages.py` and `config.py` are copied into the runner image. **They must
  only import the standard library and each other** (no FastAPI, no chromadb).
- Python runs with `-E -s` (not `-I`, which would break imports between project files) and the "strict"
  rlimit profile (1 GB memory, no forking). Node and the JVM use the "runtime" profile, because they need
  threads.
- Node runs programs with `--disallow-code-generation-from-strings` plus the permission model (read-only
  access to the work directory). For tests:
  - In local mode, all test files load in one process under the permission model (no coverage).
  - Inside the container (`SANDBOX_CONTAINER=1`), `node --test` runs with coverage.
- Static checks block code before it runs. When adding a rule, add a test in `tests/test_security.py` or
  `tests/test_multilang.py` for both a blocked and an allowed example.

### Accounts
- `AUTH_MODE=none` (default): no users; `current_user` is `None` and everything is allowed. Project IDs are
  plain names.
- `AUTH_MODE=accounts`: `verify_access` reads the HttpOnly `wb_session` cookie (or a Bearer token for
  scripts) and requires `X-Requested-With: workbench` on POST/PUT/DELETE. Project IDs are `owner/name`.
  Routes use `{project_id:path}`, and `/members` routes are declared before the plain project routes.
- Use `access_project(project_id, user, minimum)` for every project-scoped endpoint (roles: viewer < editor
  < owner; admins count as owner). It answers 404 for projects the user can't see.
- Call `charge(user, "ai" | "run", cost)` (or the `AiQuota` / `RunQuota` dependencies) on endpoints that
  use the model or run code.
- Saves send `base_revision`; `projects.save()` raises `ConflictError` (HTTP 409) when it is stale. Never
  write project files outside `projects.project_lock()`.
- Code execution in accounts mode needs `SANDBOX_URL` (or `ALLOW_PROCESS_SANDBOX=true`); `runner_client`
  refuses otherwise.
- Uploaded documents are namespaced `username/filename` in accounts mode; check them with
  `check_document_access()`.

### Frontend
- All requests go through `lib/api.ts`: it sends the session cookie and the CSRF header, adds the
  optional API key, and turns errors into readable messages. Never call `fetch` directly, and never store
  session tokens in `localStorage`.
- `VITE_API_URL` defaults to `/api` (same site). `vite.config.ts` proxies `/api` to `VITE_PROXY_TARGET` in
  development; Caddy does it in production.
- Use `ws.projectId` (not the display name) for every project, Git and sharing call; `projectPath()`
  encodes it for URLs.
- Shared state lives in `App.tsx` and is exposed via `useWorkbench()`. Views keep only local UI state.
- AI edits must go through `proposeChange()` so the user reviews the diff; only apply directly when the
  project is empty.
- The app is **offline-first**: don't add CDN scripts, web fonts or external assets.
- Follow the existing design tokens in `index.css` (`--surface`, `--accent-1`, …) and the components in
  `components/ui.tsx`. ESLint enforces React hooks rules; don't call setState synchronously inside effects.

## Gotchas

- Source files were edited on Windows by some contributors (CRLF line endings); `git diff` may show
  whole-file changes caused only by line endings.
- `frontend/node_modules` installed on Windows does not build on Linux (missing Rolldown native binary).
  Run `npm install` on the machine you build on.
- `docker compose` refuses to start without `SANDBOX_TOKEN` in `.env`. This is intentional.
- JavaScript coverage is measured only inside the sandbox container (`SANDBOX_CONTAINER=1`), because
  Node's permission model, used in local mode, disables coverage. Java coverage is not measured (`null`).
- Running a test client and uvicorn in the same Python process can make Starlette see a false
  "disconnect" in streaming responses. Test cancellation with a separate client process (e.g. `curl`).
- Small local models sometimes ignore the FILE format; `ask_for_files()` falls back to treating the whole
  answer as the entry file.
- Nothing in this repo has been validated against real Ollama output end-to-end yet; tests use mocks.
