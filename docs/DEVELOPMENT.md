# Development Guide

## Prerequisites

- **OS:** Windows 10 or Windows 11 (x64) — required for `pywin32`, Windows Credential Manager (`keyring`), Windows Search integration, and Electron NSIS builds.
- **Node.js:** `>= 22` (verified on `v22.23.2` / `npm 10.9.8`)
- **Python & Package Manager:** `uv` (verified on `uv 0.12.0`) managing **Python 3.12** (`>=3.12,<3.13` per `backend/pyproject.toml`).

---

## 1. Initial Setup (Clean Clone)

Install backend and frontend dependencies separately:

```powershell
# 1. Backend virtual environment and locked dependencies
cd backend
uv sync --locked

# 2. Frontend dependencies
cd ..\app
npm ci
```

Validate your local tooling and configuration:

```powershell
cd ..
.\scripts\validate-env.ps1
```

---

## 2. Configure Environment (Optional for Dev)

Secrets can be saved either through **Settings & Governance → Keys** / **Integrations** in the running app (stored in Windows Credential Manager) or via `backend/.env` for CLI scripts and local development:

```powershell
Copy-Item backend\.env.example backend\.env
```

Edit `backend/.env` with your AI provider settings and any connector keys. See [CONFIGURATION.md](CONFIGURATION.md) for details.

Verify your AI model connection (prints available models and sends one test prompt without printing keys):

```powershell
cd backend
uv run python -m agentos --llm-check
```

---

## 3. Running in Development Mode

Start both the Electron UI (Vite dev server) and the Python FastAPI backend (`127.0.0.1` on an ephemeral port):

```powershell
cd app
npm run dev
```

Electron automatically starts `backend\.venv\Scripts\python.exe -m agentos` with a random per-launch `AGENTOS_TOKEN`.

### Running Backend Checks Standalone

`backend/agentos/__main__.py` exits early if started without `AGENTOS_TOKEN` (because the Electron main process owns the session token). Standalone CLI modes available for development:

```powershell
cd backend

# Verify all lazy-imported modules, SQLite schema, and keyring backend
uv run python -m agentos --self-check

# Verify LLM provider connectivity
uv run python -m agentos --llm-check

# Read-only check of connected Google / Slack / Discord accounts
uv run python scripts/check_connectors.py --channel atlas-dev
```

---

## 4. Common Development Commands

| Task | Directory | Command |
|---|---|---|
| Full verification suite | Repo root | `.\scripts\verify.ps1` |
| Environment check | Repo root | `.\scripts\validate-env.ps1` |
| Start Electron + backend | `app/` | `npm run dev` |
| TypeScript type check | `app/` | `npm run typecheck` |
| Build renderer/main/preload | `app/` | `npm run build` |
| Headless Electron smoke check | `app/` | `npm run smoke` |
| Backend unit & API tests | `backend/` | `uv run pytest -q` |
| Backend module self-check | `backend/` | `uv run python -m agentos --self-check` |
| Build PyInstaller backend | `app/` | `npm run pack:backend` |
| Build full Windows installer | `app/` | `npm run dist` |

---

## 5. Development Workflow Notes

- **Test data:** Synthetic Project Atlas fixtures live in `testdata/project-atlas/` (`team.md`, `Q3 notes/launch-plan.md`, `pricing.md`, `risks.md`).
- **Smoke isolation:** `npm run smoke` uses `%TEMP%\agentos-smoke` via `AGENTOS_DATA_DIR`, so it never modifies your real `%APPDATA%\AgentOS\data` database.
- **Line endings:** `.editorconfig` and `.gitattributes` standardize LF for source/docs and CRLF for PowerShell scripts.
