# AgentOS Roadmap

This roadmap distinguishes what is **implemented in the current codebase** from what is **partially verified** and what is **planned for future releases**, based on `docs/product/AGENTOS_BUILD_PLAN.md`, `docs/product/AGENTOS_PRD.md`, and source inspection.

---

## 1. Implemented (Current MVP Codebase)

- **Desktop & Local Security Boundary:** Electron 45 + React 19 + TypeScript UI (`app/`) communicating with a `127.0.0.1` FastAPI backend (`backend/`) via per-launch `X-AgentOS-Token` and allowlisted IPC routes.
- **Orchestration Engine:** Supervisor structured planning with clarification rounds (up to 3) and 1 repair attempt, dependency-aware parallel step execution (`ThreadPoolExecutor`, max 4), SQLite crash/restart recovery, and read-only transient retries.
- **Governance & Approvals:** Admin / Member / Auditor RBAC profiles, raise-only risk policy overrides, SHA-256 payload-locked approvals with configurable expiry (5–60 min, default 15), native Electron confirmation dialog (`X-AgentOS-Confirmed`), and append-only hash-chained audit logs (`Verify chain`).
- **All 9 UI Screens:** Dashboard, Command Center, Execution Workspace, Orchestration (graph/step view), Approvals, Memory, Integrations, Audit Logs (with decision tree), and Settings & Governance.
- **Connectors & Tools (22 tools):**
  - Local files (`files.search`, `files.read`, `files.move`, `files.delete` via Recycle Bin) with Windows Search + bounded folder scan and scope modes (`selected_folders`, `user_folders`, `whole_pc`).
  - Web research (`web.search`, `web.fetch` via Tavily).
  - Google (`gmail.search`, `gmail.read`, `gmail.draft`, `gmail.send`, `calendar.freebusy`, `calendar.create_event`) via Desktop OAuth PKCE loopback.
  - Slack (`slack.list_channels`, `slack.read_channel_history`, `slack.post_message`) via Bot Token (`xoxb-...`) with read-back verification and non-notifying mention escaping.
  - Discord (`discord.read_channel`, `discord.post_message`) via Bot Token REST v10.
  - GitHub (`github.list_issues`, `github.list_pull_requests`, `github.create_issue`) via OAuth Device Flow (`public_repo`).
- **Memory & Adaptation:** Per-profile memory (`memory.search`, `memory.save`) with local `fastembed` + `sqlite-vec` hybrid search and keyword fallback, run feedback ratings, and repeated-goal recommendations.
- **LLM Flexibility:** Gemini, Groq, OpenAI-compatible endpoints, and local Ollama (including removable drive detection by volume label/serial).
- **Windows Packaging:** PyInstaller + electron-builder NSIS installer configuration (`AgentOS-Setup-0.1.0.exe`).

---

## 2. Partially Implemented / In Verification

- **End-to-End Live Connector Validation:** Backend unit/API tests (307 cases) pass with mock transports; live validation against real Google, Slack, Discord, and GitHub test accounts and the 20-task benchmark with all connectors enabled is ongoing ([TEST_PLAN.md](testing/TEST_PLAN.md), [BENCHMARK.md](testing/BENCHMARK.md)).
- **Code Signing & Public Distribution:** NSIS packaging builds an unsigned installer; code signing and public OAuth verification (Google verified app, public Slack OAuth flow) are not yet configured.

---

## 3. Planned (Post-MVP, per PRD & Build Plan)

- **Near-Term (P1 / Stretch):**
  - Microsoft 365 connector (Outlook mail & calendar via Microsoft Graph)
  - Jira connector (or expanded project management integrations)
  - MCP client support (`langchain[mcp]`) for external tool servers
  - Admin PIN / stronger local profile lock and audit export (`FR-AUD-08`)
  - Linting (`ruff`, `eslint`) and automated coverage thresholds in CI
- **Longer-Term (P2 / Enterprise):**
  - Salesforce & GUI automation drivers
  - Scheduled / background triggers and proactive workflow execution
  - Cross-device encrypted sync and organization-shared memory
  - Enterprise SSO/OIDC, centralized policy management, and SIEM audit export
