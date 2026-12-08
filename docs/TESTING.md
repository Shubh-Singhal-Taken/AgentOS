# Testing Guide

AgentOS uses layered verification: automated offline unit/API tests, TypeScript & Vite build checks, headless Electron IPC smoke tests, read-only live connector checks, and manual end-to-end test scenarios.

---

## 1. Automated Backend Suite (`pytest`)

Runs against an in-memory SQLite database, scripted/fake LLM generators, and mock HTTP transports (`backend/tests/`):

```powershell
cd backend
uv run pytest -q
```

Verified baseline on current working tree: **307 passed**.

Key test modules include:
- Governance & Approvals: `test_governance.py`, `test_api_execution.py`, `test_executor.py`, `test_step_retry.py`
- Planning & Reasoning: `test_planner.py`, `test_plan_validation.py`, `test_generator.py`, `test_reasoner.py`, `test_providers.py`, `test_templates.py`
- Audit & Settings: `test_audit.py`, `test_api_settings.py`, `test_api_runs.py`, `test_app.py`
- Memory & Adaptation: `test_tools_memory.py`, `test_vector_memory.py`, `test_api_memory.py`, `test_adaptation.py`, `test_ollama_drive.py`
- Tools & Connectors: `test_tools_files.py`, `test_tools_web.py`, `test_tools_google.py`, `test_tools_slack.py`, `test_tools_discord.py`, `test_tools_github.py`, `test_api_connectors.py`

Run with coverage (`pytest-cov` is in `[dependency-groups].dev`):

```powershell
cd backend
uv run pytest --cov=agentos --cov-report=term-missing
```

---

## 2. Frontend Type Check & Build

```powershell
cd app
npm run typecheck
npm run build
```

---

## 3. Electron Headless Smoke Test

`npm run smoke` builds the Electron bundle and launches `electron . --smoke` (`app/src/main/smoke.ts`) against an isolated throwaway folder `%TEMP%\agentos-smoke`:

```powershell
cd app
npm run smoke
```

What it verifies:
1. Main process spawns the Python backend and renderer shows **Backend connected**.
2. First-run Admin profile creation works through the UI.
3. Renderer security boundary: generic `window.agentos.api` refuses approval decisions (`forbidden`), and `window.agentos.decide` validates malformed payloads (`validation`).
4. All core routes (`workspace`, `orchestration`, `approvals`, `integrations`, `settings`, `memory`, `audit`, `dashboard`, `command`) render expected data from the live local backend.

Optional environment variables:
- `AGENTOS_SMOKE_PROFILE=<name>`: enables full UI profile creation + route sweep.
- `AGENTOS_SMOKE_SCREENSHOT=<path.png>`: captures screenshots per visited screen.

---

## 4. Packaged Backend Self-Check

Confirm that PyInstaller bundled all lazy imports, `sqlite-vec`, `fastembed`, and `keyring`:

```powershell
# Development environment
cd backend
uv run python -m agentos --self-check

# Packaged executable
.\packaging\dist\agentos-backend\agentos-backend.exe --self-check
```

---

## 5. Live Integration & Benchmark Checks (Test Accounts Only)

### Read-Only Connector Smoke Check
After connecting Google and Slack (or Discord) in **Integrations**:

```powershell
cd backend
uv run python scripts/check_connectors.py --channel atlas-dev
```

Performs read-only checks (Gmail search, Calendar free/busy, Slack `list_channels` + history, Discord read) without sending or posting anything.

### 20-Task Planning & Execution Benchmark
```powershell
cd backend
uv run python scripts/benchmark.py
```

Runs 20 synthetic goals using isolated memory/runs and never approves high-impact actions. Recorded baseline in [docs/testing/BENCHMARK.md](testing/BENCHMARK.md):
- **Valid plans:** `20/20`
- **Verified completions:** `6/20` *(web, Google, and Slack connectors were not connected during that recorded run, and 4 cases had unexpected tool sets)*
- **Approval gates observed:** `0/0` *(unmeasured because high-impact actions were not triggered when connectors were disconnected or tool sets differed)*
- **Median planning request:** `20.791 s`

### Manual Test Plan & Flagship Demo
- Full test matrix (`T-01` through `T-54`): [docs/testing/TEST_PLAN.md](testing/TEST_PLAN.md)
- End-to-end W-01 walkthrough: [docs/demo/W01_DEMO_SCRIPT.md](demo/W01_DEMO_SCRIPT.md)
