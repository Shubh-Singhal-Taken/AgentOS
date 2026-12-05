# AgentOS Build Plan (MVP, 1–6 December 2026)

| Field | Value |
|---|---|
| Status | **Approved by the builder on 1 Dec 2026** (with the pendrive model-folder addition) |
| Builder | One developer (you), working with Claude Code |
| Window | Day 0 = Tue 1 Dec (setup) · Days 1–4 = 2–5 Dec (build) · Day 5 = Sun 6 Dec (package, test, demo) |
| Target | A Windows installer (`AgentOS-Setup.exe`) that runs the flagship workflow end to end with real accounts |
| Specification | `AGENTOS_PRD.md`, `AGENTOS_DESIGN_WIREFRAMES_AND_PROTOTYPES.md`, `AGENTOS_REQUIREMENTS_TRACEABILITY.md`; §2 lists the changes to them |

## 1. What "Done" Means on 6 December

1. **Install:** `AgentOS-Setup.exe` installs on Windows 10/11 and runs without Python or Node installed.
2. **Flagship workflow W-01:**
   - One goal produces a plan preview.
   - Three steps run in parallel: read the team channel (Slack, or Discord), summarise a notes folder, find free Calendar slots.
   - Three approvals follow: the Calendar invite, the Gmail email and the Slack (or Discord) post.
   - Every action is verified against the real app, and the run ends with an honest final status.
3. **Governance:** high-impact actions never run without approval of the exact payload. Editing a payload forces a new approval, rejecting it means nothing is sent, and approvals expire after 15 minutes.
4. **Memory:** preferences and team facts are remembered per profile and recalled in later plans. The user can view, edit and delete them.
5. **Audit:** every decision and action is in a hash-chained log, and "Verify chain" detects tampering.
6. **Screens:** all nine screens work for the MVP flows, as specified in the design document.
7. **Tests:** automated tests for the safety-critical parts pass. The 20-task benchmark results are recorded **as measured**, including misses.

## 2. Decisions and Changes to the Approved Specification

| Area | Approved PRD | This plan | Why |
|---|---|---|---|
| Team chat connector | Slack (P0) | **Discord** (P0); Slack stays on the roadmap. **Updated Day 4: Slack built as well** (bot token, `slack.list_channels`, `slack.read_channel_history`, `slack.post_message`), so both ship | You had no Slack, and Discord is free with no review for small bots. Problem Statement 37 names Slack, so it was added on Day 4 using a free workspace and the app manifest in `docs/testing/` |
| Project tool | Jira (P1) | **GitHub** issues and pull requests (Should) | Free. The device-code login needs no secret in the .exe |
| Microsoft 365 | P2 | **Stretch.** Outlook mail and calendar through Microsoft Graph, only if Days 1–5 finish early; otherwise right after 6 Dec | ~1 day of work. College and work accounts may need IT-admin consent for mail access |
| File scope | Allow-listed sandbox folders | Scope switch: **Selected folders** (default) / **My user folders** / **Whole PC (find and read)** | Your request. See §5 for the safety rules |
| File search | Folder scan | **Windows Search index** for whole-PC search; semantic memory index only for chosen folders | Instant search with no rescanning; fits 8 GB of RAM |
| Delete | High-impact, approval | Same, **plus: always to the Recycle Bin**, never permanent | Recoverable |
| LLM | Provider not chosen (D-01) | **Gemini free tier** (main), **Groq free tier** (backup), **Ollama local 3–4B model** (offline and private option) behind one interface | No paid APIs. Your GPU (GTX 1650, 4 GB) fits only small local models. Gemini's free tier uses submitted content to improve Google's products, so demos use **test accounts and synthetic data only**, and the app shows a notice when a cloud model is selected |
| Local model location | — | Settings → **Local model folder**, which may point to a **pendrive** (formatted exFAT or NTFS, because FAT32 can't hold files over 4 GB). AgentOS finds the folder again when the drive letter changes. If the pendrive is unplugged, it says so and falls back to the cloud model | Lets you carry the model to a demo PC with no internet. The pendrive only stores the model; the PC's RAM and graphics card still do the work |
| Web research | Provider not chosen (D-08) | **Tavily** free plan (1,000 credits a month) | Free, no card, simple API |
| Installer | P1 | **P0, Day 5** | You need the .exe |
| Distribution | — | **Each installation is self-contained.** Every user brings their own API key, Slack app or Discord bot, and accounts. Google sign-in uses your project for up to 100 test users, or the user's own Google OAuth client (entered on the setup screen) | No server and no shared quota. Nothing secret is embedded in the .exe |
| Persona and journey data | Slack channel `#atlas-dev` | Discord channel `#atlas-dev`; **from Day 4 also the Slack channel `#atlas-dev`, as specified** | Follows the connector change |
| Orchestration engine (decided on Day 2) | LangGraph supervisor graph | **Custom execution engine** on the same SQLite database: one coordinator per run, a pool of 4 worker threads for parallel steps, state saved after every step | Approvals, retries and resume rules are the safety core of AgentOS, so they are written as explicit, tested code rather than framework behaviour. It also keeps LangGraph out of the installer. The design is the same as planned: supervisor plan → parallel dispatch → approval pause → verify → final report. The submitted reports name LangGraph; this row records the change |
| Live updates (decided on Day 2) | Server-Sent Events | **Polling** the local backend about every 0.75 s while a run is active | Simpler and more robust behind the Electron main-process proxy; the backend is on the same PC, so the cost is negligible |

The PRD, traceability matrix and design document will be updated to match these decisions (Day 4 evening, about 30 minutes).

## 3. Technology Stack

Versions were checked on 1 Dec 2026 and will be pinned in lockfiles.

| Layer | Choice |
|---|---|
| Desktop shell | Electron 45 + electron-vite 6 + React 19 + TypeScript |
| Local backend | Python 3.12 (managed by `uv`, inside the project) + FastAPI 0.165 + Uvicorn, bound to `127.0.0.1` with a new session token at every launch |
| Orchestration | Custom engine (`backend/agentos/orchestration/executor.py`): supervisor plan, dependency-aware parallel dispatch (thread pool of 4), approval pause bound to a SHA-256 payload hash, read-only retries, resume after restart. All state in SQLite. *(Planned as LangGraph 1.2; changed on Day 2, see §2.)* |
| LLM | LangChain integrations: `langchain-google-genai`, `langchain-groq`, `langchain-ollama`, selected in Settings. Structured (JSON-schema) plan output |
| Storage | SQLite (WAL) + `sqlite-vec` for memory vectors + `fastembed` (small English embedding model, CPU) |
| Secrets | Windows Credential Manager through `keyring`. Tokens never reach the renderer, the database or the logs |
| Connectors | Gmail and Calendar (`google-api-python-client`, `google-auth-oauthlib`, loopback sign-in with PKCE) · Slack Web API (bot token from the user's own app, `httpx`) · Discord REST API (bot token, `httpx`) · GitHub REST API (OAuth device flow) · Windows Search (`pywin32`/OLE DB) + `send2trash` · Tavily |
| Tests | pytest (unit and orchestration, using fake LLM and fake tools), a scripted integration smoke test against real test accounts, and a 20-task benchmark runner |
| Packaging | PyInstaller (backend as a one-folder executable) inside electron-builder (NSIS installer `AgentOS-Setup.exe`) |

## 4. Repository Layout

```
AgentOS/
├── app/                     Electron + React (TypeScript)
│   ├── src/main/            starts the backend, session token, IPC, notifications
│   ├── src/preload/         narrow, typed bridge to the renderer
│   └── src/renderer/        9 screens + shared components (from the prototype's design tokens)
├── backend/                 Python (uv project)
│   ├── agentos/
│   │   ├── api/             REST + Server-Sent Events, role checks
│   │   ├── orchestration/   supervisor graph, plan schema, worker agents
│   │   ├── tools/           registry, executor, verifiers
│   │   ├── connectors/      google/, discord/, github/, files/, web/  (microsoft/ = stretch)
│   │   ├── governance/      roles, policy (YAML), risk tiers, approvals (payload hash)
│   │   ├── memory/          embeddings, store, retrieval (per profile)
│   │   ├── audit/           hash chain, decision tree, verify
│   │   ├── llm/             provider factory: gemini, groq, ollama
│   │   └── db/              schema + numbered migrations
│   └── tests/
├── packaging/               PyInstaller spec, electron-builder config
└── docs/                    product docs (existing) + submitted reports
```

## 5. File Access Rules (whole-PC mode)

| Action | Allowed where | Risk tier |
|---|---|---|
| Find (Windows Search) | Whole PC, in the chosen scope | Read |
| Read and summarise | Files in the chosen scope. The app shows that file text goes to the selected cloud model | Read |
| Create, move, rename | User folders and other drives in the scope | Write (one-click confirm) |
| Delete | Same | High-impact (approval) → Recycle Bin |
| Never | `C:\Windows`, Program Files, other users' profiles, hidden/system files, browser profiles, `.ssh`, AgentOS's own data | Blocked in code; the app also runs without administrator rights |

## 6. Day-by-Day Schedule

Each day ends with a working demo of that day's scope and a run of the automated tests.

### Day 0 · Tue 1 Dec (evening) · Setup (≈ 2 h, mostly your accounts; §9 is the checklist)
- **Me:**
  - Redirect every cache (npm, uv, Electron, electron-builder, fastembed, Ollama) to `D:\dev-cache`, because C: has only 6 GB free.
  - Install Python 3.12 through `uv` on D:. The `python` on your PATH belongs to another app's environment and won't be used.
  - Scaffold `app/` and `backend/`.
- **You:** create the accounts and keys in §9 and save them in `backend/.env`. Don't paste keys into the chat.
- **Exit:** the desktop window opens and shows "Backend connected", so the Electron-to-FastAPI link with its session token works.

### Day 1 · Wed 2 Dec · Plan and govern
- Database schema and migrations: profiles, runs, plan steps, approvals, memory items, audit events, tool calls.
- Profiles and roles (Admin, Member, Auditor) with a first-run setup screen.
- Hash-chained audit service with a Verify function.
- LLM provider factory (Gemini, Groq, Ollama) with structured output. **Supervisor planning:** goal → clarification if ambiguous → validated plan (steps, agent, tool, dependencies, risk tier).
- Tool registry with typed schemas. Policy and risk classification (Read, Write, High-impact, Blocked).
- **Screens:** app shell, Command Center (goal composer and plan preview).
- **Tests:** plan-schema validation, policy decisions, audit chain and tamper detection.
- **Exit:** typing the W-01 goal shows a validated plan with risk badges. Every step is audited.

### Day 2 · Thu 3 Dec · Execute, approve, verify
- Execution engine (custom, replacing the planned LangGraph graph; see §2):
  - parallel dispatch with dependency handling;
  - state saved after every step, with resume after restart (reads are repeated, actions never are);
  - retry of read steps after transient errors, and an honest final status.
- **Approval gate:**
  - the step waits in `awaiting_approval` and the run in `WAITING_FOR_APPROVAL`;
  - SHA-256 payload hash with a 15-minute expiry;
  - an edit invalidates the approval;
  - reject means not executed;
  - the hash and role are re-checked at execution.
- **File connector:** scope switch, Windows Search, read and summarise, move and rename, delete to the Recycle Bin.
- **Research connector:** Tavily search and fetch, with sources cited.
- Live run updates in the UI (polling, see §2) and Windows notifications for approvals.
- **Screens:** Task Execution Workspace, Agent Activity and Orchestration View, Approval Center.
- **Carried over from the Day 1 code review**, required before any tool runs:
  - The executor recomputes each step's risk tier and approval requirement with the current policy at execution time. It never trusts the values stored at planning time.
  - It fills in templates, re-validates the arguments against the tool's schema, and only then computes the approval payload hash.
  - Approvals are confirmed in the main process (a native confirmation), not only through the renderer's profile header.
- **Tests:** approval negative tests, which must block 100%; failure injection (timeout, malformed output, retry exhaustion); kill-and-resume.
- **Trial package build** (PyInstaller + electron-builder), so installer problems surface early rather than on Day 5.
- **Exit:** a files-and-research goal runs in parallel, pauses for a delete approval, and ends with a verified result.

### Day 3 · Fri 4 Dec · Real connectors
- **Google:**
  - sign-in in the browser;
  - Gmail read, draft and send;
  - Calendar free/busy and create event;
  - verifiers that read back the sent email and the created event;
  - the option to use your own Google OAuth client.
- **Discord:**
  - bot-token connection;
  - read a channel and post a message;
  - a verifier that reads the posted message back.
- **Communication and Scheduler agents** wired to these tools. Integrations Hub screen, showing connection status, scopes and each tool's risk tier.
- **Flagship W-01 runs end to end** against the test accounts: three parallel reads → three approvals → verification → final report.
- **Tests:** a scripted integration smoke test against the real test accounts.
- **Exit:** W-01 works live. Expired or revoked tokens show a reconnect prompt.

### Day 4 · Sat 5 Dec · Memory, adaptation, remaining screens · *code freeze at night*
- **Semantic memory:**
  - fastembed + sqlite-vec, filtered per profile;
  - types: preference, project, team, episode and feedback;
  - recalled in planning, with sources cited;
  - view, edit and delete.
- **Adaptation:** run feedback (thumbs up or down) and recommendations for repeated goals.
- **GitHub connector** (Should): device-code sign-in, list issues and pull requests, create an issue (Write tier).
- **Screens:** Dashboard, Semantic Memory, Audit and Activity Logs (with decision tree and Verify chain), Settings and Governance (roles, risk policy, file scope, LLM provider, privacy notice).
- **Local model folder** setting (pendrive support): finds the folder by drive label, shows an "unplugged" message, falls back to the cloud model (~1 h).
- **Tests:** memory isolation between profiles; recommendation trigger.
- Update the PRD, traceability matrix and design document with the §2 changes.
- **Exit:** all nine screens work. Feature freeze.

### Day 5 · Sun 6 Dec · Package, test, demonstrate
- PyInstaller backend build → electron-builder NSIS installer → **install test on a separate Windows user account** (a clean profile with no dev tools).
- Run the 20-task benchmark and record the KPIs **as measured**.
- Short README: install, connect accounts, privacy note, and the SmartScreen "More info → Run anyway" step.
- Demo script for W-01. Bug fixes only.
- **Exit:** `AgentOS-Setup.exe` installs and runs W-01 on the clean account.

**Stretch, only if everything above is done:** a Microsoft connector (Outlook mail and calendar through Microsoft Graph). Otherwise it is the first task after 6 Dec.

## 7. Cut Lines (if a day runs late)

These are dropped in this order. Nothing in §1 items 1–3 is ever cut.

1. Microsoft stretch.
2. GitHub connector.
3. Recommendations simplified to "you ran this goal 3 times; save it as a workflow?".
4. Orchestration View: static plan graph instead of live animation.
5. Ollama local model support, including the pendrive model folder (Gemini and Groq remain).
6. Whole-PC scope reduced to "Selected folders + My user folders".

## 8. Hardware Limits and How the Plan Handles Them

| Limit | Handling |
|---|---|
| 7.8 GB RAM (about 1 GB free with your usual apps open) | Close Chrome and other heavy apps while developing. Use cloud LLMs during development. The embedding model is small and runs on the CPU. The local model is optional |
| C: has 6 GB free | All caches, models and build output go on D: (Day 0) |
| GTX 1650, 4 GB | Local models capped at 3–4B parameters. Expect 10–30 s per plan locally, against a target of ≤ 8 s with cloud models |
| Unsigned installer | Windows SmartScreen warning on first run. The README explains it. Code signing costs money and is out of scope |

## 9. Your Day 0 Checklist (≈ 60–90 minutes)

Keep keys out of the chat. Save them in `backend/.env`, which is ignored by git and created on Day 0.

1. **Google Cloud** (existing project):
   - Enable the **Gmail API** and **Google Calendar API**.
   - On the OAuth consent screen choose *External* and leave it in *Testing*. Add your own Gmail as a test user.
   - Create credentials → **OAuth client ID → Desktop app**. Download the JSON file and tell me its path.
   - A **separate test Gmail account** is recommended for demos.
2. **Gemini API key:** create one in Google AI Studio (free tier).
3. **Discord:**
   - Create a server, *AgentOS Test*, with a text channel `#atlas-dev`.
   - In the Developer Portal create an application → Bot → copy the token. Turn on **Message Content Intent**.
   - Invite the bot with *View Channel*, *Read Message History* and *Send Messages*.
4. **GitHub:** Settings → Developer settings → OAuth Apps → New. Tick **Enable Device Flow**; any callback URL works. Copy the **client ID** (no secret is needed). Create a test repository.
5. **Tavily:** a free API key, for web research.
6. **Groq:** an optional free key, as a backup LLM.

I'll generate the synthetic Project Atlas data (notes folder, team facts), and you'll send two or three test emails and Calendar events to the test account.

## 10. Testing and Honesty Rules

- Tests are written alongside each feature. The safety-critical areas get unit tests first: approvals, policy, audit chain and memory isolation.
- Success is only shown after verification against the real app. Partial results are labelled "Partially succeeded".
- Benchmark and KPI results are recorded exactly as measured, including failures. Nothing is described as working until it has run.
- Git: I'll propose one commit per finished day. **Nothing is committed or pushed without your OK.**

## 11. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Five days is tight for one person | High | Strict cut lines (§7); a demo at the end of every day so slippage is visible early |
| Free-tier LLM limits reached during testing | Medium | Groq backup; fake LLM in automated tests; caching of plans during development |
| Small free models produce invalid plans | Medium | JSON-schema output, validation with one repair attempt, deterministic governance |
| Google test sign-ins expire after 7 days | Certain | Reconnect prompt; re-sign-in before the demo |
| Prompt injection through email or Discord content | Medium | Content treated as data; policy outside the LLM; approval for every write and send |
| PyInstaller or electron-builder packaging issues on the last day | Medium | A trial package build at the end of Day 2, not first on Day 5 |
| Low RAM during development | Medium | One app at a time; no local model during development |
| Profiles are not authenticated: anyone using the same Windows account can pick any profile, including the Admin (found in the Day 1 review) | Accepted for the MVP | Windows accounts separate people. Profiles separate roles and memory within one account. This is documented in the app. Approvals get a main-process confirmation on Day 2. An Admin PIN is a post-MVP option |
| The audit log can be rewritten by someone with direct access to the database file | Low | The database refuses edits and deletes (triggers), and Verify chain detects partial edits. A keyed hash or an external anchor is post-MVP |

## 12. Approval

Reply **APPROVE** to start Day 0, or tell me what to change, for example connector priorities, dates or cut-line order.
