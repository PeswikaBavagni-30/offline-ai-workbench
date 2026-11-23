# Offline AI Workbench - Deployment Guide

Beginner-friendly. Start at the section matching your goal.

## Table of Contents

1. [Local Development](#1-local-development)
2. [Running with Docker Compose](#2-running-with-docker-compose)
3. [Deploying to a Linux Cloud VM](#3-deploying-to-a-linux-cloud-vm)
4. [Configuring Environment Variables](#4-configuring-environment-variables)
5. [Firewall Port Requirements](#5-firewall-port-requirements)
6. [Managing Ollama Models](#6-managing-ollama-models)
7. [Hosting the Frontend Elsewhere (e.g. Vercel)](#7-hosting-the-frontend-elsewhere-eg-vercel)
8. [Reverse Proxy - HTTPS with Caddy](#8-reverse-proxy---https-with-caddy)
9. [Checking Logs](#9-checking-logs)
10. [Restarting Services](#10-restarting-services)
11. [Updating the Application](#11-updating-the-application)
12. [Backing Up Persistent Data](#12-backing-up-persistent-data)
13. [Troubleshooting](#13-troubleshooting)
14. [Security, Accounts and the Sandbox](#14-security-limitations)
15. [Recommended VM Configuration](#15-recommended-vm-configuration)

---

## 1. Local Development

### Prerequisites

- Python 3.12+
- Node.js 20+ (frontend, and to run JavaScript projects)
- Ollama: https://ollama.com/download
- Optional, for Java projects: a JDK 17+ (`javac` + `java`) and the JUnit 5 console launcher
  ([junit-platform-console-standalone](https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/1.11.4/)).
  Point `JUNIT_JAR` at the downloaded jar. Without it Java code runs, but Java tests don't.

By default local development is **single-user** (`AUTH_MODE=none`) and code runs in a
**local sandboxed subprocess** (`SANDBOX_URL` empty). To try accounts locally:
`AUTH_MODE=accounts uvicorn backend.main:app ...` — the first account you create is the admin.

### Start the Backend (Windows)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Backend: http://127.0.0.1:8000  
Swagger docs: http://127.0.0.1:8000/docs

### Start the Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:5173

### Run Tests

```bash
pytest
```

---

## 2. Running with Docker Compose

### Prerequisites

- Docker Desktop (Windows/macOS) or Docker Engine (Linux)

### Configure and Start

```bash
cp .env.example .env
# Edit .env: set SANDBOX_TOKEN (required)

# Build the web app once. Caddy serves frontend/dist and proxies /api to the backend,
# so the app and the API share one site (needed for the HttpOnly sign-in cookie).
cd frontend && npm install && npm run build && cd ..

docker compose up --build -d
```

Open `http://localhost/` (or your server's address). Rebuild the frontend after updating the code.

Services started:

- **caddy** — serves the web app and proxies `/api` to the backend, on ports 80/443
- **backend** — FastAPI on port 8000 (internal)
- **runner** — the code sandbox: runs all user/AI code (Python, JavaScript, Java) with no internet access
- **ollama** — LLM service (internal only, NOT publicly accessible)
- **model-puller** — downloads required AI models on first run

### Check Containers

```bash
docker compose ps
```

`caddy`, `backend`, `runner`, `ollama` should show: `running (healthy)`

> Before the first start, set `SANDBOX_TOKEN` in `.env` (compose refuses to start without it).
> With the default `AUTH_MODE=accounts`, open the app and create the first account: it becomes the admin.
> After your team has signed up, set `ALLOW_REGISTRATION=false` and restart.  
`model-puller` shows `exited (0)` when complete — this is correct.

### Watch Model Download Progress

```bash
docker compose logs model-puller -f
```

Downloads on first run (total ~7 GB, takes 5–20 minutes):

- `nomic-embed-text`: 274 MB  
- `qwen3:4b`: 2.5 GB  
- `qwen2.5-coder:7b`: 4.7 GB  

### Stop (Data Is Preserved)

```bash
docker compose down
```

> **IMPORTANT**: Never add the `-v` flag unless you want to permanently delete all volumes (ChromaDB, projects, documents, Ollama models).

---

## 3. Deploying to a Linux Cloud VM

### Step 1: Choose a VM

> **WARNING**: Free-tier VMs cannot run these models. You need real resources.

**Minimum:** 4 vCPU, 16 GB RAM, 60 GB SSD, Ubuntu 22.04 LTS  
**Recommended:** 8 vCPU, 32 GB RAM, 120 GB SSD

Best value providers:

- **Hetzner Cloud** CPX41 (8 vCPU, 16 GB) ~€15/month
- **DigitalOcean** General Purpose 4 vCPU / 16 GB
- **AWS EC2** `m7i.xlarge` (4 vCPU, 16 GB)
- **Azure** `Standard_D4s_v5` (4 vCPU, 16 GB)

### Step 2: Install Docker on the VM

```bash
ssh ubuntu@YOUR_VM_IP
sudo apt-get update && sudo apt-get upgrade -y
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
newgrp docker
docker --version
docker compose version
```

### Step 3: Clone and Configure

```bash
git clone https://github.com/PeswikaBavagni-30/offline-ai-workbench.git
cd offline-ai-workbench
cp .env.example .env
nano .env
```

Set in `.env`:

```
ALLOWED_ORIGINS=https://YOUR-VERCEL-DOMAIN.vercel.app
OLLAMA_HOST=http://ollama:11434
```

### Step 4: Start and Wait for Models

```bash
docker compose up --build -d
docker compose logs model-puller -f
```

Wait for: `All models initialized successfully.`

### Step 5: Verify

```bash
docker compose ps
curl http://localhost:8000/health
docker compose exec ollama ollama list
```

---

## 4. Configuring Environment Variables

### Root `.env` (Docker / VM)

| Variable | Description | Example |
|----------|-------------|---------|
| `ALLOWED_ORIGINS` | CORS origins (comma-separated) | `https://app.vercel.app,http://localhost:5173` |
| `OLLAMA_HOST` | Ollama URL | `http://ollama:11434` |
| `CHROMA_PATH` | ChromaDB path | `chroma_db` |
| `API_KEY` | Required `X-API-Key` for all endpoints except `/` and `/health`. **Set it on any public server.** Enter the same value in the UI sidebar ("Backend Access Key"). | `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ENABLE_CODE_EXECUTION` | `false` disables `/run-code` and `/run-tests` | `true` |
| `CHAT_MODEL` / `CODE_MODEL` / `EMBED_MODEL` | Ollama models to use | `qwen3:4b` / `qwen2.5-coder:7b` / `nomic-embed-text` |
| `MAX_UPLOAD_MB` | Max SRS upload size | `20` |

### Frontend `.env.local` (local dev only)

| Variable | Description | Example |
|----------|-------------|---------|
| `VITE_API_URL` | Backend URL for browser | `http://127.0.0.1:8000` |

> This file is **gitignored**. Never commit it.

---

## 5. Firewall Port Requirements

### Open These Ports

| Port | Purpose |
|------|---------|
| 22 | SSH |
| 80 | HTTP (Caddy) |
| 443 | HTTPS (Caddy) |

### Keep These Closed

| Port | Service |
|------|---------|
| 8000 | FastAPI (behind Caddy; Docker binds it to 127.0.0.1 only) |
| 11434 | Ollama (internal only) |

### Ubuntu UFW

```bash
sudo ufw allow ssh
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

---

## 6. Managing Ollama Models

```bash
# List models
docker compose exec ollama ollama list

# Pull a model manually
docker compose exec ollama ollama pull qwen3:4b
docker compose exec ollama ollama pull qwen2.5-coder:7b
docker compose exec ollama ollama pull nomic-embed-text

# Test a model
docker compose exec ollama ollama run qwen3:4b "Hello, are you working?"
```

---

## 7. Hosting the Frontend Elsewhere (e.g. Vercel)

**Recommended:** let Caddy serve the frontend (section 2). Same site, so nothing else to configure.

If you host the frontend on another site (e.g. `https://your-project.vercel.app`):

1. The backend **must use HTTPS with a domain** (section 8). Cross-site cookies only work over HTTPS.
2. In Vercel → **Settings → Environment Variables**, set `VITE_API_URL=https://api.yourdomain.com/api` and
   redeploy.
3. In `.env` on the VM:

   ```
   ALLOWED_ORIGINS=https://your-project.vercel.app
   COOKIE_SAMESITE=none
   ```

4. Restart: `docker compose up -d backend caddy`.

> Some browsers block third-party cookies entirely. If sign-in doesn't stick, serve the frontend through
> Caddy instead.

---

## 8. Reverse Proxy - HTTPS with Caddy

The `Caddyfile` in the project root configures Caddy automatically.  
With just an IP address, it serves HTTP on port 80 immediately.

### Adding a Domain with Automatic HTTPS

1. Point your domain DNS A record to your VM IP.
2. Edit `Caddyfile`:

```
api.yourdomain.com {
    reverse_proxy backend:8000
    encode zstd gzip
}
```

3. Restart:

```bash
docker compose restart caddy
```

Caddy automatically gets a free TLS certificate from Let's Encrypt.

---

## 9. Checking Logs

```bash
docker compose logs backend -f
docker compose logs ollama -f
docker compose logs caddy -f
docker compose logs backend --tail 100
```

---

## 10. Restarting Services

```bash
# Restart specific service
docker compose restart backend

# Restart everything
docker compose restart

# Full stop and start (no rebuild)
docker compose down && docker compose up -d

# Rebuild after code changes
docker compose up --build -d
```

---

## 11. Updating the Application

```bash
git pull origin main
docker compose up --build -d backend
curl http://localhost:8000/health
```

---

## 12. Backing Up Persistent Data

Run these on Linux/macOS:

```bash
mkdir -p backups

# ChromaDB
docker run --rm \
  -v offline-ai-workbench_chroma_data:/source \
  -v $(pwd)/backups:/backups \
  alpine tar czf /backups/chroma_backup.tar.gz -C /source .

# Projects
docker run --rm \
  -v offline-ai-workbench_projects_data:/source \
  -v $(pwd)/backups:/backups \
  alpine tar czf /backups/projects_backup.tar.gz -C /source .

# Documents
docker run --rm \
  -v offline-ai-workbench_documents_data:/source \
  -v $(pwd)/backups:/backups \
  alpine tar czf /backups/documents_backup.tar.gz -C /source .

# Accounts and project sharing (SQLite: users, password hashes, sessions)
docker run --rm \
  -v offline-ai-workbench_app_data:/source \
  -v $(pwd)/backups:/backups \
  alpine tar czf /backups/accounts_backup.tar.gz -C /source .
```

> Back up `projects` and `app_data` together: project ownership lives in the accounts database.

> Ollama models can be skipped — they can always be re-pulled.

---

## 13. Troubleshooting

### Backend won't start

```bash
docker compose logs backend
```

Common causes:
- Ollama health check still pending — wait 30 seconds and retry
- `ALLOWED_ORIGINS` missing or malformed in `.env`

### Ollama unreachable

```bash
docker compose restart ollama
# wait 30 seconds
docker compose logs ollama --tail 30
```

### Models not loaded

```bash
docker compose exec ollama ollama list
```

If empty, pull manually (see Section 6).

### Frontend CORS error

1. Check `ALLOWED_ORIGINS` in `.env` exactly matches your Vercel URL (no trailing slash)
2. `docker compose restart backend`
3. `docker compose logs backend | grep origins`

### Frontend can't reach backend

1. Check `VITE_API_URL` is set correctly in Vercel project settings
2. Check ports 80/443 are open: `sudo ufw status`
3. Test: `curl http://YOUR_VM_IP/health`

### ChromaDB data lost

This only happens if you ran `docker compose down -v`.  
Always use `docker compose down` (without `-v`) to stop while preserving data.

### Container keeps restarting

```bash
docker compose logs <service-name> --tail 50
```

Usually a misconfiguration in `.env` or an unreachable dependency.

---

## 14. Security Limitations

> **IMPORTANT**: Read this before exposing the application publicly.

### Accounts and Access Control

- `AUTH_MODE=accounts` (the Docker default): everyone signs in.
  - **Passwords** are hashed with scrypt.
  - **Sessions** live in an **HttpOnly cookie** (`wb_session`; JavaScript can't read it), marked Secure
    automatically over HTTPS. Only a SHA-256 hash of the session is stored.
  - **CSRF protection:** every state-changing request must carry `X-Requested-With: workbench`.
  - **Lockouts:** after 5 failures per username, or 20 per client IP, within 10 minutes. They are stored in
    the database, so restarts don't reset them.
  - **Content-Security-Policy:** Caddy sends a strict CSP (the app needs no external resources).
- The first account is the **admin** and can open every project. Set `ALLOW_REGISTRATION=false` once your team
  has signed up.
- **Every user has a private project namespace** (`owner/name`), so names never collide and other people's
  projects stay invisible unless shared.
- Projects have **owners** (edit, share, delete), **editors** (edit, save, commit) and **viewers** (open, run,
  read).
- **Saves are locked per project and written atomically.** The revision check means two people can't
  silently overwrite each other's work, even with several backend workers.
- **Fair use:**
  - Per-user quotas (`AI_REQUESTS_PER_HOUR`, `RUNS_PER_MINUTE`).
  - A queue in front of Ollama (`LLM_CONCURRENCY`).
  - Stopping an Auto Build or an extraction also stops the model.
- Uploaded SRS documents are private to the uploader, and visible to people the project is shared with.
- `API_KEY` remains available as an extra shared secret in front of everything (optional with accounts).
- `/`, `/health` and the sign-in endpoints stay public.

### Code Execution — the Sandbox Container

All code runs in the separate **runner** container, never in the API container:

- **No internet:** it is only attached to the `sandbox` network (`internal: true`), so it can't reach the
  internet, Ollama, or your other services. Only the backend can talk to it, with `SANDBOX_TOKEN`.
- **No secrets:** it has no access to projects, documents, the accounts database or any API keys. It only
  receives the files of the run.
- **Locked down:** read-only root filesystem, a 256 MB tmpfs work directory, non-root user, all Linux
  capabilities dropped, `no-new-privileges`, `pids_limit: 128`, `mem_limit: 1g`, 2 CPUs.
- **Per run:** fresh temp directory, minimal environment, kernel limits (CPU time, file size, open files;
  for Python also 1 GB memory and no forking), JVM/Node heap caps, timeouts (5 s run / 20 s tests, ×3 for
  Java), output truncated at 10,000 characters.
- **Static checks** still run first: AST analysis for Python, pattern rules for JavaScript and Java.
- **In accounts mode, code never runs outside the container** (unless you explicitly set
  `ALLOW_PROCESS_SANDBOX=true` on a trusted single machine).
- **JavaScript programs run under Node's permission model:** read-only access to their own files, no writes,
  no child processes, no `eval`. This is enforced by the runtime, not by pattern matching.
- Kill switch: `ENABLE_CODE_EXECUTION=false`.

### Strongest Isolation: gVisor

[gVisor](https://gvisor.dev) gives the sandbox its own user-space kernel, so even a kernel exploit inside user
code does not reach the host kernel. On the Docker host:

```bash
# Install runsc (see https://gvisor.dev/docs/user_guide/install/ for the current instructions)
sudo apt-get install -y runsc        # after adding the gVisor apt repository
sudo runsc install                   # registers the "runsc" runtime with Docker
sudo systemctl restart docker
```

Then set `SANDBOX_RUNTIME=runsc` in `.env` and run `docker compose up -d runner`.
**Settings → Sandbox** in the app shows `container (gVisor)` when it is active.

### Remaining Limitations

- Without gVisor, the sandbox shares the host kernel (standard container isolation).
- Java has no runtime permission model in process mode; in a shared setup the container is its boundary
  (which is why accounts mode requires it).
- In local development (`SANDBOX_URL` empty) code runs in a subprocess of the API: fine for yourself, not for
  other people.

### Verdict

**Team use:** Docker Compose as shipped (accounts + sandbox container), ideally with gVisor.
**Anonymous public use:** add gVisor, keep registration closed or moderated, and consider rate limiting at Caddy.

---

## 15. Recommended VM Configuration

| Resource | Minimum | Recommended |
|----------|---------|-------------|
| CPU | 4 vCPU | 8 vCPU |
| RAM | 16 GB | 32 GB |
| Disk | 60 GB SSD | 120 GB SSD |
| OS | Ubuntu 22.04 | Ubuntu 22.04 |

### Disk Breakdown

| Data | Approximate Size |
|------|-----------------|
| `nomic-embed-text` | 274 MB |
| `qwen3:4b` | 2.5 GB |
| `qwen2.5-coder:7b` | 4.7 GB |
| OS + Docker + ChromaDB | ~10 GB |
| Projects and documents | Variable |
| **Total minimum** | **~20 GB** |
| **Recommended free disk** | **60+ GB** |

### GPU (Optional — Much Faster)

Any NVIDIA GPU with 8+ GB VRAM dramatically improves inference speed.  
Ollama auto-detects CUDA. Add to the `ollama` service in `docker-compose.yml`:

```yaml
deploy:
  resources:
    reservations:
      devices:
        - driver: nvidia
          count: all
          capabilities: [gpu]
```
