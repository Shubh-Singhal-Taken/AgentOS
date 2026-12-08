# AgentOS

**Autonomous Multi-Agent Orchestration and Enterprise Workflow Operating System**

AgentOS is a local-first Windows desktop application that turns natural-language goals into inspectable, dependency-aware multi-agent plans and executes them across your local files, web research, email, calendar, team chat, and code repositories—with mandatory human-in-the-loop approvals and a tamper-evident audit trail.

---

## Project Vision

Knowledge workers lose hours switching between disconnected tools (email, calendars, Slack/Discord, GitHub, and local files). AgentOS unifies these workflows behind a **Supervisor + Worker** architecture where an AI planner drafts the plan, deterministic governance code enforces roles and risk tiers, and **every high-impact external action waits for explicit user confirmation of the exact payload** before running.

---

## Capabilities Status

### Implemented (Current Build)
- **Desktop Shell & Local Security Boundary:** Electron 45 + React 19 + TypeScript frontend communicating with a `127.0.0.1` FastAPI backend authenticated by a per-launch 32-byte `X-AgentOS-Token`.
- **9 UI Screens:** Dashboard, Command Center, Execution Workspace, Orchestration (graph & step view), Approvals, Memory, Integrations, Audit Logs (with decision tree), and Settings & Governance.
- **Custom SQLite Orchestration Engine:** Supervisor structured planning (up to 3 clarification rounds + 1 repair attempt), parallel step execution (`MAX_PARALLEL_STEPS = 4`), crash/restart state recovery, and read-only transient retries.
- **Governance & Native Approval Gate:** Admin / Member / Auditor RBAC profiles, raise-only risk overrides, SHA-256 payload-locked approvals (default 15-min expiry), native Electron confirmation dialog (`X-AgentOS-Confirmed`), and append-only hash-chained audit log (`Verify chain`).
- **22 Tools across 7 Connectors:**
  - **Local Files:** `files.search`, `files.read` (TXT/MD/PDF/DOCX), `files.move`, `files.delete` (Recycle Bin via `send2trash`), Windows Search OLE DB + bounded scan, configurable scope (`selected_folders`, `user_folders`, `whole_pc`).
  - **Web Research:** `web.search`, `web.fetch` (Tavily).
  - **Google:** `gmail.search`, `gmail.read`, `gmail.draft`, `gmail.send`, `calendar.freebusy`, `calendar.create_event` (Desktop OAuth PKCE loopback).
  - **Slack:** `slack.list_channels`, `slack.read_channel_history`, `slack.post_message` (bot token `xoxb-...`, non-notifying mentions, read-back verification, manifest in [docs/testing/slack-app-manifest.json](docs/testing/slack-app-manifest.json)).
  - **Discord:** `discord.read_channel`, `discord.post_message` (REST v10 bot token, `allowed_mentions` disabled, read-back verification).
  - **GitHub:** `github.list_issues`, `github.list_pull_requests`, `github.create_issue` (OAuth Device Flow, `public_repo`).
  - **Memory & Adaptation:** `memory.search`, `memory.save` (per-profile `fastembed` + `sqlite-vec` hybrid vector/keyword search), run feedback, and repeated-goal recommendations.
- **Multi-Provider LLM Support:** Gemini, Groq, OpenAI-compatible endpoints, and local Ollama (including removable drive detection by volume label and serial).
- **Windows Installer Packaging:** PyInstaller backend + electron-builder NSIS configuration (`AgentOS-Setup-0.1.0.exe`).

### Partially Implemented / Planned
- **In Verification:** Live end-to-end connector testing (`docs/testing/TEST_PLAN.md`) and benchmark evaluation with all external connectors connected (`docs/testing/BENCHMARK.md`).
- **Planned (Post-MVP):** Microsoft 365 (Outlook/Graph), Jira/MCP client support, code-signed installers, verified public OAuth apps, and enterprise SSO/sync. See [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Electron + React 19 UI (Sandboxed Renderer)"] -->|contextBridge + IPC Allowlist| MAIN["Electron Main Process (Native Approval Dialog)"]
    MAIN -->|HTTP 127.0.0.1 + X-AgentOS-Token| API["FastAPI Backend (Python 3.12)"]
    API --> ENG["Planner & Parallel Execution Engine"]
    ENG --> GOV["Governance & Audit (SHA-256 Chain)"]
    ENG --> MEM["Profile Memory (SQLite + sqlite-vec)"]
    API --> KEY["Windows Credential Manager (keyring)"]
    ENG --> TOOLS["Files · Tavily · Google · Slack · Discord · GitHub"]
```

For detailed component, state-machine, IPC, and schema documentation, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Technology Stack

| Layer | Technology |
|---|---|
| **Desktop Shell** | Electron 45, electron-vite 6, React 19, TypeScript 7 |
| **Local Backend** | Python 3.12 (`uv`), FastAPI 0.165, Uvicorn 0.55, Pydantic 2 |
| **LLM & Embeddings** | LangChain (`google-genai`, `groq`, `ollama`, `openai`), `fastembed` (`all-MiniLM-L6-v2`) |
| **Storage & Secrets** | SQLite (WAL) + `sqlite-vec`, Windows Credential Manager (`keyring`) |
| **Packaging** | PyInstaller 6.22, electron-builder 26 (Windows x64 NSIS) |

---

## Repository Structure

```text
AgentOS/
├── app/                 # Electron + React + TypeScript desktop app
├── backend/             # Python FastAPI backend, orchestration, governance, tools, tests
│   ├── agentos/         # Core application package
│   └── scripts/         # check_connectors.py and benchmark.py
├── packaging/           # PyInstaller spec (agentos-backend.spec) and entry point
├── scripts/             # Developer verification & environment validation scripts
├── testdata/            # Synthetic Project Atlas fixture files
├── docs/                # Technical guides, PRD, build plan, test plan, demo script
└── .github/             # CI/CD workflows, Dependabot, PR & issue templates
```

---

## System Requirements

- **OS:** Windows 10 or Windows 11 (x64)
- **Development runtimes:** Node.js `>= 22` (`npm 10+`), `uv` with Python `3.12` (`>=3.12,<3.13`)
- **Packaged `.exe` users:** Windows 10/11 x64 only (no Python or Node.js required)

---

## Quick Start (End-User Installer)

1. Open the Windows x64 installer supplied with the build (`AgentOS-Setup-0.1.0.exe`). If Windows SmartScreen appears, verify the installer source before selecting **More info → Run anyway**.
2. Choose an installation folder and open **AgentOS** from Start. Wait for **Backend connected**, enter a display name, and select **Create Admin profile**.
3. Open **Settings & Governance → AI model** to choose your provider/model, and save your matching API key under **Keys** (stored in Windows Credential Manager).
4. Under **File access**, choose **Selected folders** and add your notes folder (for this checkout, `D:\Projects\AgentOS\testdata\project-atlas`).
5. Connect external apps as Admin under **Integrations** or **Settings & Governance → Connected apps**:
   - **Google:** Enable Gmail & Calendar APIs, download a **Desktop app** OAuth JSON, save its full path, and click **Sign in with Google**.
   - **Slack:** Create an app from [docs/testing/slack-app-manifest.json](docs/testing/slack-app-manifest.json), install to your workspace, `/invite @AgentOS` in `#atlas-dev`, paste the `xoxb-...` token, and click **Connect**.
   - **Discord:** Enable **Message Content Intent**, invite the bot with channel read/send permissions, paste the bot token, and click **Connect**.
   - **GitHub:** Create an OAuth App with **Device Flow** enabled, save `GITHUB_CLIENT_ID` under **Settings & Governance → Keys**, then click **Sign in with GitHub**.
6. In **Command Center**, try: *"Summarise my Project Atlas notes: pricing change, top three risks and owners."* → **Plan** → **Run plan**.

---

## Local Development Setup

### 1. Install Dependencies
```powershell
cd backend
uv sync --locked

cd ..\app
npm ci
```

### 2. Configure Environment (Optional for Dev)
Keys can be saved in the UI (**Settings & Governance → Keys**) or placed in `backend/.env` for CLI checks:
```powershell
Copy-Item backend\.env.example backend\.env
```
See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for all environment variables and credential precedence.

### 3. Run in Development Mode
```powershell
cd app
npm run dev
```

### 4. Run Standalone Backend Checks
```powershell
cd backend
uv run python -m agentos --self-check
uv run python -m agentos --llm-check
uv run python scripts/check_connectors.py --channel atlas-dev
```

---

## Testing & Verification

Run all local checks from the repository root:

```powershell
.\scripts\validate-env.ps1
.\scripts\verify.ps1
```

Or run individual commands:

```powershell
# Frontend typecheck, build, and headless Electron smoke test
cd app
npm run typecheck
npm run build
npm run smoke

# Backend unit & API tests (307 tests)
cd ..\backend
uv run pytest -q
```

See [docs/TESTING.md](docs/TESTING.md) and [docs/testing/TEST_PLAN.md](docs/testing/TEST_PLAN.md) for details.

---

## Building & Deployment

Build the PyInstaller backend and Windows NSIS installer:

```powershell
cd app
npm run dist
```

Output: `packaging/dist/installer/AgentOS-Setup-0.1.0.exe`.

> **Docker:** Not supported or applicable — AgentOS relies on Windows-native APIs (Windows Credential Manager, Windows Search OLE DB, `pywin32`, Recycle Bin, and Electron NSIS). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## Security & Governance

- Backend binds strictly to `127.0.0.1` and requires a per-launch `X-AgentOS-Token`.
- Secrets live in **Windows Credential Manager**, never in SQLite, renderer state, or audit payloads.
- High-impact actions require native Electron confirmation locked to the SHA-256 hash of exact arguments.
- Please report vulnerabilities privately following [SECURITY.md](SECURITY.md).

---

## Contributing, Roadmap & Documentation

- **Documentation Hub:** [docs/README.md](docs/README.md)
- **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md)
- **Code of Conduct:** [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- **Changelog:** [CHANGELOG.md](CHANGELOG.md)
- **Roadmap:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Release Guide:** [docs/RELEASE.md](docs/RELEASE.md)
- **W-01 Demo Script:** [docs/demo/W01_DEMO_SCRIPT.md](docs/demo/W01_DEMO_SCRIPT.md)

---

## License

No root `LICENSE` file has been selected yet. Licensing selection requires explicit repository owner approval before public distribution (tracked in [docs/AUDIT_REPORT.md](docs/AUDIT_REPORT.md)).
