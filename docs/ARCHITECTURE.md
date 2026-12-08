# AgentOS Architecture

This document describes the **actual implemented architecture** verified in the `app/`, `backend/`, and `packaging/` source trees.

---

## 1. High-Level System Overview

AgentOS is a **local-first Windows desktop application**. All orchestration, policy evaluation, memory storage, credential management, and audit logging run locally on the user's machine; external calls go only to the configured AI provider and the external services explicitly connected by an Admin.

```mermaid
flowchart LR
    subgraph Desktop["Electron Desktop Shell (app/)"]
        R["React 19 Renderer (Sandboxed)"]
        P["Preload Bridge (window.agentos)"]
        M["Electron Main Process (IPC + Native Dialog)"]
        R -->|contextBridge| P
        P -->|ipcMain| M
    end

    subgraph Backend["Local Python Backend (127.0.0.1)"]
        API["FastAPI + Uvicorn (X-AgentOS-Token)"]
        PLN["Supervisor Planner"]
        ENG["Custom Execution Engine (4-thread pool)"]
        GOV["Governance & Approvals (SHA-256 hash)"]
        MEM["Memory & Embeddings (fastembed + sqlite-vec)"]
        AUD["Append-Only Hash-Chained Audit Log"]
        API --> PLN
        API --> ENG
        ENG --> GOV
        PLN --> MEM
        ENG --> AUD
        GOV --> AUD
    end

    subgraph LocalStorage["Windows Local Storage"]
        DB["SQLite WAL (%APPDATA%/AgentOS/data/agentos.sqlite3)"]
        K["Windows Credential Manager (keyring service: AgentOS)"]
    end

    subgraph External["External APIs & Local Tools"]
        LLM["LLM Provider (Gemini / Groq / OpenAI-compatible / Ollama)"]
        G["Google (Gmail + Calendar)"]
        S["Slack Web API"]
        D["Discord REST v10"]
        GH["GitHub REST API"]
        TV["Tavily Web API"]
        FS["Windows Files & Search"]
    end

    M -->|HTTP 127.0.0.1| API
    ENG --> DB
    MEM --> DB
    AUD --> DB
    API --> K
    PLN --> LLM
    ENG --> LLM
    ENG --> G
    ENG --> S
    ENG --> D
    ENG --> GH
    ENG --> TV
    ENG --> FS
```

---

## 2. Frontend-to-Backend Boundary (`app/` ↔ `backend/`)

1. **Process Launch (`app/src/main/backend.ts`):**
   - Electron reserves an ephemeral loopback port on `127.0.0.1` and generates a 32-byte random hex session token (`AGENTOS_TOKEN`).
   - In development (`!app.isPackaged`), it spawns `backend/.venv/Scripts/python.exe -m agentos`.
   - In packaged builds (`app.isPackaged`), it spawns `resources/backend/agentos-backend.exe` (built by PyInstaller).
2. **Authentication (`backend/agentos/app.py`):**
   - FastAPI binds only to `127.0.0.1`.
   - Middleware checks `X-AgentOS-Token` on every request using `hmac.compare_digest`. The renderer never sees this token.
   - Swagger/ReDoc/OpenAPI endpoints are disabled (`docs_url=None, redoc_url=None, openapi_url=None`).
3. **Renderer Isolation (`app/src/main/index.ts`, `app/src/preload/index.ts`, `app/src/main/ipc.ts`):**
   - `BrowserWindow` runs with `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, and blocks in-window navigation (`will-navigate` prevented; `https://` links open externally).
   - `window.agentos` exposes only `health`, `api`, `decide`, and `notify`.
   - `ipc.ts` restricts `agentos:api` to an explicit `(method, RegExp)` route allowlist, validates `x-agentos-profile` as a 32-char hex ID, and caps request bodies at 64 KB.
4. **Native Approval Gate (`app/src/main/decide.ts`):**
   - Approval decision routes are **excluded** from the generic `agentos:api` allowlist.
   - Decisions must go through `agentos:decide`, which re-fetches the pending approval from the backend, verifies the `payload_hash`, renders a native Electron confirmation dialog showing the exact arguments, and attaches `X-AgentOS-Confirmed: <payload_hash>` only after the user clicks **Approve and run**.

---

## 3. Orchestration & Run Lifecycle

AgentOS uses a custom SQLite-backed execution engine (`backend/agentos/orchestration/executor.py`) rather than an external graph framework (recorded in `docs/product/AGENTOS_BUILD_PLAN.md`).

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> PLANNING
    CREATED --> FAILED: Interrupted before planning
    PLANNING --> CLARIFYING: Ambiguous goal (up to 3 rounds)
    PLANNING --> PLAN_READY: Validated plan
    PLANNING --> FAILED: Validation/LLM error
    CLARIFYING --> PLANNING: User answers
    CLARIFYING --> CANCELLED
    PLAN_READY --> RUNNING: User clicks Run plan
    PLAN_READY --> CANCELLED
    RUNNING --> WAITING_FOR_APPROVAL: High-impact step reached
    RUNNING --> RETRYING: Transient read error
    RUNNING --> SUCCEEDED
    RUNNING --> PARTIALLY_SUCCEEDED
    RUNNING --> FAILED
    RUNNING --> CANCELLED
    WAITING_FOR_APPROVAL --> RUNNING: Approved / Rejected / Expired
    WAITING_FOR_APPROVAL --> CANCELLED
    RETRYING --> RUNNING
    RETRYING --> CANCELLED
    PARTIALLY_SUCCEEDED --> RUNNING: Retry eligible step
    FAILED --> RUNNING: Retry eligible step
```

### Execution Guarantees
- **Planning (`planner.py`):** LLM generates a structured `PlanDraft` (with up to 1 automatic repair attempt). `validate_plan` checks tools against `backend/agentos/catalog.py`.
- **Parallelism (`executor.py`):** One coordinator per run dispatches dependency-ready steps across a `ThreadPoolExecutor` of up to `MAX_PARALLEL_STEPS = 4` workers.
- **Re-validation at Execution Time:** Before running any step, templates are resolved, arguments are re-validated against Pydantic `ToolArgs` schemas, and `Policy.decide()` recomputes the risk tier using the owner's current role.
- **Read vs. Action Retry Safety:** Only `read`-tier steps retry automatically on transient errors (`RETRY_DELAYS_S = (1.0, 3.0)`). Write/high-impact actions never auto-retry—even after an app crash (`INTERRUPTED_ACTION` warning).
- **Post-Action Verification:** External write/high-impact actions (Gmail send, Calendar create event, Slack post, Discord post, GitHub create issue) verify the result by reading it back or flag uncertain network/timeout states as `maybe_sent`.

---

## 4. Governance, Profiles, and Audit

- **Roles (`backend/agentos/governance.py`, `backend/agentos/profiles.py`):**
  - `admin`: Manages integrations, keys, AI settings, file scope, policy overrides, and profiles; can view all runs and audit events.
  - `member`: Can submit goals, run plans, manage own memory, and approve own runs.
  - `auditor`: Read-only access to plans, approvals, memory, and audit logs; cannot run tools or modify memory.
- **Risk Tiers:** `read` → `write` → `high_impact` → `blocked`. Policy overrides in Settings can **only raise** a tool's tier, never lower it.
- **Approvals (`backend/agentos/orchestration/approvals.py`):** Default expiry is 15 minutes (configurable 5–60 minutes in Settings). Editing arguments invalidates the old approval and generates a new `payload_hash`.
- **Audit Log (`backend/agentos/audit.py`):** Append-only SQLite table `audit_events` guarded by `BEFORE UPDATE` and `BEFORE DELETE` triggers (migration 2). Each row stores `hash = SHA-256(prev_hash + "|" + canonical_json(fields))`. Sensitive keys (`token`, `secret`, `password`, `api_key`, etc.) are automatically replaced with `[redacted]`.

---

## 5. Persistence & Memory Layers

- **SQLite Database (`backend/agentos/db.py`, `backend/agentos/migrations.py`):**
  - Stored at `%APPDATA%\AgentOS\data\agentos.sqlite3` (overridable via `AGENTOS_DATA_DIR`).
  - Uses WAL mode, `foreign_keys = ON`, `busy_timeout = 5000`, and 4 numbered schema migrations:
    - **v1:** `profiles`, `runs`, `plan_steps`, `approvals`, `tool_calls`, `memory_items`, `audit_events`, `settings`
    - **v2:** `audit_events_no_update` and `audit_events_no_delete` triggers
    - **v3:** Step/run execution metrics, final report JSON, `edited_from` on approvals
    - **v4:** `memory_vectors` `sqlite-vec` virtual table (`FLOAT[384]`, cosine distance) with invalidation triggers
- **Semantic Memory & Adaptation (`embeddings.py`, `memory_store.py`, `adaptation.py`):**
  - Uses `fastembed` (`sentence-transformers/all-MiniLM-L6-v2`) locally on CPU when cached (`FASTEMBED_CACHE_PATH`, default `D:\dev-cache\fastembed`), falling back gracefully to keyword ranking when unavailable.
  - Memory items are strictly isolated by `profile_id` across 5 types: `preference`, `project`, `team`, `episode`, `feedback`.
  - Goals run 3+ times (`RECOMMEND_AFTER = 3`) are surfaced as one-click recommendations on the Dashboard.
- **Secrets (`backend/agentos/credentials.py`):**
  - Precedence: **Windows Credential Manager** (`keyring`, service `"AgentOS"`) → **OS environment variables** → **`backend/.env`** (dev only).

---

## 6. Tool Catalog & Connectors (22 Tools)

Defined in `backend/agentos/catalog.py` and wired in `backend/agentos/tools/setup.py`:

| Connector | Tools | Default Risk Tiers | Auth / Mechanism |
|---|---|---|---|
| `files` | `files.search`, `files.read`, `files.move`, `files.delete` | `read`, `read`, `write`, `high_impact` | Windows Search OLE DB + bounded folder scan, `pypdf`, `python-docx`, `send2trash` (Recycle Bin only) |
| `web` | `web.search`, `web.fetch` | `read`, `read` | Tavily API (`TAVILY_API_KEY`) + HTTP fetch |
| `memory` | `memory.search`, `memory.save` | `read`, `write` | Local SQLite + `sqlite-vec` / keyword search |
| `google` | `gmail.search`, `gmail.read`, `gmail.draft`, `gmail.send`, `calendar.freebusy`, `calendar.create_event` | `read`, `read`, `write`, `high_impact`, `read`, `high_impact` | Desktop OAuth2 PKCE loopback (`GOOGLE_OAUTH_CLIENT_FILE` + `GOOGLE_OAUTH_TOKEN`) |
| `slack` | `slack.list_channels`, `slack.read_channel_history`, `slack.post_message` | `read`, `read`, `high_impact` | Bot User OAuth Token (`xoxb-...`, `SLACK_BOT_TOKEN`) |
| `discord` | `discord.read_channel`, `discord.post_message` | `read`, `high_impact` | Bot token REST v10 (`DISCORD_BOT_TOKEN`) |
| `github` | `github.list_issues`, `github.list_pull_requests`, `github.create_issue` | `read`, `read`, `high_impact` | OAuth Device Flow (`GITHUB_CLIENT_ID` + `GITHUB_TOKEN`, `public_repo` scope) |

---

## 7. Repository Dependency Overview

```mermaid
flowchart TB
    Root["AgentOS Repo"]
    App["app/ (Electron 45 + React 19 + TS 7 + electron-vite 6)"]
    Backend["backend/ (Python 3.12 + FastAPI 0.165 + Pydantic 2 + LangChain)"]
    Packaging["packaging/ (PyInstaller 6.22 + electron-builder 26 NSIS)"]
    Docs["docs/ (Product specs, Architecture, Test plans, Demo scripts)"]

    Root --> App
    Root --> Backend
    Root --> Packaging
    Root --> Docs
    Packaging -->|bundles backend_entry.py| Backend
    Packaging -->|bundles out/ + resources/backend| App
```
