<div align="center">

# ⚡ Offline AI Workbench

**From requirements to tested, traceable code — written by AI that runs entirely on your own machine.**

Upload a Software Requirements Specification, and local LLMs turn it into a working multi-file project
in Python, JavaScript or Java: code, tests, self-repair, traceability, code review and documentation.
No cloud AI, no API bills, and your code never leaves your server.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-6-3178C6?logo=typescript&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-local%20LLMs-000000)
![Docker](https://img.shields.io/badge/Docker-compose-2496ED?logo=docker&logoColor=white)

<img src="docs/screenshots/auto-build.png" alt="Auto Build: requirements become code, tests, self-repair and traceability" width="900">

</div>

---

## ✨ What it does

| | Feature | What you get |
|---|---|---|
| 🪄 | **Auto Build** | Requirements → code → tests → run → **AI self-repair** until tests pass → traceability matrix, with live progress |
| 📄 | **SRS understanding** | Upload a PDF / Markdown / text spec, extract numbered requirements (`REQ-001 …`), and chat with it (answers cite the source) |
| 💻 | **Code Studio** | Multi-file projects with a file tree and editor. The AI sees and edits the **whole project**, and every change is shown as a diff you accept or reject |
| 🌐 | **Three languages** | Python (pytest), JavaScript (Node `node:test`), Java (JUnit 5), with line coverage for Python (JavaScript coverage inside the sandbox container) |
| 🧪 | **Tests & debugger** | Generate tests, run them in a sandbox, then *Explain* or *Fix with AI* when something fails |
| 🛡 | **Quality & docs** | Streaming AI code review (security, maintainability, performance) and technical documentation |
| 📊 | **Project report** | One-click audit (pass rate, coverage, security, requirement coverage), exported as **PDF** or Markdown |
| 👥 | **Teams** | Accounts, a private project space per user, sharing with **owner / editor / viewer** roles, protection against overwriting each other, per-project Git with the right commit author |
| 🔒 | **Sandbox** | All code runs in a separate container with **no internet access**, a read-only filesystem and strict limits, optionally under **gVisor** |

## 📸 Screenshots

<table>
  <tr>
    <td><img src="docs/screenshots/code-studio.png" alt="Code Studio with file tree, editor and console"><br><b>Code Studio</b>: multi-file projects, run in the sandbox</td>
    <td><img src="docs/screenshots/ai-diff-review.png" alt="Reviewing a multi-file AI change"><br><b>AI changes</b>: reviewed file by file before applying</td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/screenshots/share-project.png" alt="Sharing a project with roles" width="640"><br><b>Sharing</b>: owners, editors and viewers</td>
  </tr>
</table>

## 🏗 How it works

```mermaid
flowchart LR
    UI["React + Monaco UI<br/>(browser)"] -->|"/ and /api"| CADDY["Caddy<br/>HTTPS · web app · CSP"]
    CADDY -->|"REST + streaming"| API["FastAPI backend"]
    API -->|prompts| OLL["Ollama<br/>qwen2.5-coder:7b · qwen3:4b<br/>nomic-embed-text"]
    API -->|embeddings| DB[("ChromaDB<br/>SRS chunks")]
    API -->|files + command| RUN["Sandbox runner<br/>no internet · read-only · gVisor"]
    API --- FS[("Projects + Git<br/>SQLite accounts")]
```

| Model | Used for |
|---|---|
| `qwen2.5-coder:7b` | Writing, fixing and reviewing code, tests, traceability and docs |
| `qwen3:4b` | Answering questions about the SRS and extracting requirements |
| `nomic-embed-text` | Embeddings for searching the SRS |

All three run locally through [Ollama](https://ollama.com). Model names can be changed with `CODE_MODEL`, `CHAT_MODEL` and `EMBED_MODEL`.

## 🚀 Quick start

### Option A: Docker Compose (recommended, includes the sandbox and accounts)

You need **Docker** and **Node.js 20+** (to build the web app once).

```bash
git clone https://github.com/PeswikaBavagni-30/offline-ai-workbench.git
cd offline-ai-workbench
cp .env.example .env
# Edit .env: set SANDBOX_TOKEN to a long random string (required)
(cd frontend && npm install && npm run build)   # Caddy serves frontend/dist and proxies /api
docker compose up --build -d
docker compose logs model-puller -f   # first run downloads ~7 GB of models
```

Open `http://<your-server>/` and **create the first account. It becomes the admin.** See
[DEPLOYMENT.md](DEPLOYMENT.md) for domains/HTTPS, gVisor, a frontend on another host, and backups.

### Option B: Local development (single user, no Docker)

You need **Python 3.12+**, **Node.js 20+** and **[Ollama](https://ollama.com/download)**.

```bash
ollama pull qwen2.5-coder:7b && ollama pull qwen3:4b && ollama pull nomic-embed-text

# Backend: http://127.0.0.1:8000 (API docs at /docs)
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload

# Frontend: http://localhost:5173 (calls /api, which Vite proxies to the backend)
cd frontend && npm install && npm run dev
```

> **Java projects** additionally need a JDK 17+ and the
> [JUnit console launcher](https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/1.11.4/)
> (set `JUNIT_JAR` to its path). The Docker sandbox already includes both.

### Run the tests

```bash
pytest            # backend: API, sandbox, languages, accounts, projects, concurrency, runner
cd frontend && npm run lint && npm run build
```

## ⚙️ Configuration

The most important settings (all in `.env`; see [.env.example](.env.example) for the full list):

| Variable | Default | Purpose |
|---|---|---|
| `AUTH_MODE` | `none` locally · `accounts` in Docker | `accounts` = sign-in, roles and sharing |
| `ALLOW_REGISTRATION` | `true` | Set to `false` after your team has signed up |
| `SANDBOX_URL` / `SANDBOX_TOKEN` | set by Compose | Send code to the isolated runner container |
| `SANDBOX_RUNTIME` | `runc` | `runsc` = run the sandbox under gVisor |
| `ENABLE_CODE_EXECUTION` | `true` | Kill switch for running code |
| `COOKIE_SAMESITE` | `lax` | `none` (+ HTTPS) only if the frontend runs on another site |
| `AI_REQUESTS_PER_HOUR` / `RUNS_PER_MINUTE` | 200 / 30 | Per-user quotas in accounts mode |
| `LLM_CONCURRENCY` | 2 | AI requests processed at once; the rest wait in line |
| `API_KEY` | empty | Optional extra shared secret for every request |
| `ALLOWED_ORIGINS` | localhost:5173 | Frontend URLs allowed by CORS (only needed for a frontend on another site) |
| `VITE_API_URL` | `/api` | Where the frontend calls the API (same site by default) |

## 🔐 Security at a glance

- **Code is never run inside the API.** It runs in the `runner` container: internal network only (no internet),
  read-only root filesystem, non-root user, no Linux capabilities, process/memory/CPU limits, per-run timeouts.
- **Static checks first**: AST analysis for Python (blocks `__import__`, dunder escapes, `subprocess`, …) and
  pattern rules for JavaScript and Java.
- **Accounts**:
  - Sign-in is an **HttpOnly cookie** (invisible to JavaScript) with a CSRF guard and a strict Content-Security-Policy.
  - Passwords are hashed with scrypt.
  - Lockouts per user and per IP are stored in the database.
  - Every user has their own project namespace, and every project action checks roles.
- **Fair use**: per-user quotas, and a queue in front of the local AI. Stopping a job also stops the model.
- **Safe saves**: per-project locks and atomic writes, so simultaneous edits can't corrupt or silently overwrite a project.
- **Honest limits**: without gVisor the sandbox shares the host kernel. Read
  [DEPLOYMENT.md § 14](DEPLOYMENT.md#14-security-limitations) before exposing the app to the public.

## 📁 Project structure

```
backend/            FastAPI app
  main.py             app setup; routes/ holds one module per feature
  deps.py · ai.py     access control, quotas, permissions · the only gateway to the LLMs
  executor.py         runs/tests projects in Python, JavaScript, Java
  sandbox.py          static security checks + resource-limited processes
  runner_client.py    local subprocess or remote sandbox container
  auth.py             accounts, sessions, project roles (SQLite)
  projects.py         multi-file project storage (namespaces, locks, atomic writes)
  prompts.py          every LLM prompt (multi-file =====FILE: path===== format)
  rag.py · vector_store.py · embedding.py · chunker.py · document_parser.py   SRS search
sandbox_runner/     tiny HTTP service + Dockerfile for the isolated runner
frontend/src/       React app: views/ (one per page), components/, lib/
tests/              pytest suite
docs/screenshots/   images used in this README
```

## 🗺 Roadmap

- Verify every flow against real Ollama models and tune prompts for small models
- Password reset and an admin screen for managing users
- JaCoCo coverage for Java, and more languages
- Real-time collaborative editing

## 🤝 Contributing

Issues and pull requests are welcome. Run `pytest` and `npm run lint && npm run build` in `frontend/` before
opening a PR. [CLAUDE.md](CLAUDE.md) explains the architecture and conventions in depth.
