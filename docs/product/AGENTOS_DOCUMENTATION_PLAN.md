# AgentOS Documentation Plan

| Field | Value |
|---|---|
| Document | AGENTOS_DOCUMENTATION_PLAN.md |
| Version | 1.0 (approved) |
| Date | 2026-11-30 |
| Owner | Solo developer (product, design and engineering) |
| Status | **Approved** by the project owner on 2026-11-30 (response: APPROVE) |
| Implementation status | **Nothing is implemented.** At approval time the repository had no commits and no application files. Every capability below is *proposed*. |

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-11-30 | Phase 1 draft presented for approval |
| 1.0 | 2026-11-30 | Approved without changes; Phase 2 documents produced from this plan. During authoring the PRD's functional requirements grew from the estimated 70–90 to about 140, so that every screen and every integration tool has its own testable requirement |

## 1. Executive Summary

**What AgentOS is.** AgentOS is a desktop "execution layer" for knowledge work. A user states a goal in natural language. A **Supervisor Agent** breaks the goal into a structured plan and hands the steps to specialized agents (Communication, Scheduler, File & Data, Research, Memory). Those agents act through real application integrations.

**How it stays safe.**
- A deterministic **Governance** layer checks every action against roles and policy.
- High-impact actions pause for explicit human approval.
- Every outcome is verified before it is reported as a success.
- Persistent **semantic memory** carries preferences, project and team context, and execution history across tasks.
- A **tamper-evident audit trail** records each decision and action.

**What will be documented.** Five deliverables, all describing one product with one vocabulary and one MVP boundary:
1. This plan.
2. The PRD.
3. Personas and journeys.
4. The design, wireframes and prototypes document, plus a clickable HTML prototype.
5. A requirements traceability matrix.

**The 4-day MVP** delivers:
- One complete, demonstrable workflow across **Google Workspace (Gmail + Calendar), Slack and local files**, with parallel agent execution, approvals, verification, memory and audit.
- Microsoft 365, Jira and Salesforce are documented as roadmap items and are never presented as working.

## 2. Understanding of Problem Statement 37

**Sources consulted**, in priority order:
1. **PS37 official text.** Provided by the user on 2026-11-30. Authoritative.
2. **AgentOS project context.** The JSON pasted earlier in this conversation. It is not a file on disk, and it is to be saved to `docs/product/reference/`. It supplies the agent roster, execution lifecycle, security rules, prohibited shortcuts and acceptance criteria AC-01 to AC-10.
3. **Earlier 8-week plan.** `AgentOS_Detailed_8_Week_Project_Plan.docx`, dated 2026-10-11. It is **superseded** on timeline (4 days, not 8 weeks), platform (desktop, not web) and storage (SQLite, not PostgreSQL). These parts are reused: workflow state model, approval payload-hash binding, risk controls, KPI definitions and the "business claims are hypotheses" principle.
4. **Repository inspection.** The repo is empty.
5. **Dependency and licence research** from the previous turn: LangGraph 1.2, `langchain[mcp]`, sqlite-vec, fastembed, electron-vite 6. Two libraries are archived and avoided: `langgraph-supervisor` and `langchain-mcp-adapters`.

**Problems named in PS37:**

| # | Problem | Implication for the product |
|---|---|---|
| PB-1 | Fragmented toolchains and context switching (email, calendar, Slack, storage, PM tools) | One interface that acts *across* apps, not another app to check |
| PB-2 | Manual operational overhead: scheduling, cross-channel summaries, file organization, data extraction | These four tasks are the MVP's headline workflows |
| PB-3 | Brittle rule-based automation with no NL or context understanding | Plans are produced at run time from intent and memory; failures trigger re-planning, not a silent break |

**Key objectives, and what PS37 says beyond the earlier context paste:**

| ID | Objective | Sub-capabilities to cover |
|---|---|---|
| OBJ-01 | Hierarchical multi-agent orchestration | Supervisor-worker model, autonomous decomposition, dynamic planning, **parallel execution**, self-correction |
| OBJ-02 | Cross-application semantic memory | Vector-based, persistent: preferences, project context, **team hierarchies**, **cross-device state history**, secured |
| OBJ-03 | Multi-tool integrations | M365, Google Workspace, Slack, Jira, Salesforce via **OAuth2 connectors, system-level CLI actions, GUI automation drivers**. The core solution also names **local OS hooks and headless browser controllers** |
| OBJ-04 | Adaptive workflow automation | Monitor interaction patterns, feedback loops, refine routines, **proactive** contextual recommendations |
| OBJ-05 | Governance and HITL | **Zero-trust RBAC**, audit logging, mandatory approval for high-impact actions (external email broadcasts, file deletion, financial transactions). The impact section adds **permission isolation** and **auditable agent decision trees** |

**Expected business impact:**

| ID | PS37 claim | Treatment in the docs |
|---|---|---|
| BI-01 | 70%+ reduction in administrative friction | **Target hypothesis, not measured.** The PRD proposes a measurement method: timed manual baseline vs AgentOS on scripted tasks |
| BI-02 | Removing context-switching load through one conversational interface plus proactive background execution | Qualitative. Supported by the single Command Center plus recommendations |
| BI-03 | 3× faster cross-departmental execution | **Target hypothesis.** Measured only if the benchmark is run; otherwise reported as "not measured" |
| BI-04 | Enterprise-grade security: permission isolation, auditable decision trees | Mapped to governance, memory isolation and audit requirements |

**Interpretation constraint.** AgentOS must not be reduced to a chatbot, document manager, simple automation tool or isolated agent demo. Every document must show orchestration, memory, integrations, adaptation and governance working together.

## 3. Product Vision and Positioning

**Vision.** People state outcomes, not steps. A coordinated team of AI agents plans, executes, verifies and improves cross-application work, and people stay in control of anything consequential.

**Mission (MVP).** Prove on a real desktop with real accounts that a single natural-language goal can be decomposed, executed in parallel across Gmail, Google Calendar, Slack and local files, paused for approval where it matters, verified, remembered and audited end to end.

**Positioning statement.**
- **For** knowledge workers, team leads and the administrators who govern them,
- **who** lose time coordinating across disconnected applications,
- **AgentOS is** an autonomous multi-agent execution layer for the desktop
- **that** turns goals into verified cross-application outcomes with persistent context and human approval for high-impact actions.
- **Unlike** chat assistants (which advise rather than act), rule-based automation such as triggers and macros (brittle, with no understanding of intent) and single-agent copilots (one app, no governance), AgentOS coordinates specialized agents under a supervisor with enforceable policy and a tamper-evident audit trail.

**Product principles.** These are carried verbatim into the PRD.
1. *Plan visibly.* The user sees the plan before it runs.
2. *Act only through governed tools.*
3. *Never auto-approve high impact.*
4. *Verify before claiming success.*
5. *Remember deliberately.* Memory is a curated semantic store the user can edit, not chat history.
6. *Fail honestly.* Partial results are labelled partial.
7. *Least privilege by default.*
8. *Explain agent activity in plain language.*

## 4. Target Users and Stakeholders

**Personas.** These are assumption-based design personas. No user research has been conducted, and none will be implied.

| ID | Persona | Type | Why they matter |
|---|---|---|---|
| PER-01 | Individual Knowledge Worker (e.g. product analyst) | Primary | Highest-frequency user; submits goals, approves actions, curates memory |
| PER-02 | Team Lead / Project Manager | Primary | Multi-stakeholder scheduling, cross-channel status synthesis, team context |
| PER-03 | Enterprise / Workspace Administrator | Primary (governance) | Connects integrations, sets roles and policies, reviews audit |
| PER-04 | Executive Assistant / Operations Coordinator | Secondary | Heavy calendar and email coordination on behalf of others; delegation patterns |
| PER-05 | Compliance / Audit Reviewer | Secondary | Read-only audit verification; the *Auditor* role |

**Stakeholders who are not personas:**
- Competition evaluators and judges.
- The solo developer as maintainer.
- **External recipients** of agent actions, such as email recipients and Slack channel members, who are affected but never use AgentOS.
- Integration providers (Google, Slack), whose terms, scopes and rate limits apply.

Persona text will use they/them pronouns.

## 5. Core Problems and Opportunities

| Problem | Opportunity | AgentOS capability | Objective |
|---|---|---|---|
| Hunting for context across Slack, email and files before acting | Gather and synthesize in parallel | Research + File & Data + Communication agents dispatched in parallel | OBJ-01, OBJ-03 |
| Scheduling across multiple people is slow | Combine free/busy data with remembered preferences | Scheduler Agent + team memory | OBJ-02, OBJ-03 |
| Re-explaining preferences and project background every time | Persistent semantic memory | Memory Agent; editable Memory screen | OBJ-02 |
| Automations break silently | Re-plan when a step fails, then verify | Verification + bounded retry/replan + honest status | OBJ-01 |
| Fear of an AI sending the wrong email | Approval gates with an exact preview, plus edit and reject | Approval Center; approvals bound to argument hashes | OBJ-05 |
| Repeating the same weekly coordination | Learn recurring patterns; recommend | Workflow history, feedback, recommendations | OBJ-04 |
| No accountability for automated actions | Traceable decision trees | Hash-chained audit; decision tree view | OBJ-05 |

## 6. Product Scope

**In scope (product vision):**
- NL goal intake, interpretation and clarification.
- Structured planning with dependencies.
- Supervisor-worker delegation with parallel dispatch.
- Verification, retry and re-planning.
- Typed tool registry and executor.
- Integrations: Google Workspace, Slack, local file sandbox, web research, MCP adapter; Microsoft 365, Jira and Salesforce on the roadmap.
- Semantic memory: preferences, project, team, episodes, feedback.
- Adaptive recommendations.
- RBAC and policy.
- HITL approvals.
- Tamper-evident audit.
- Secure credential storage.
- A desktop app covering the nine mandatory screens.

**Out of scope for all phases documented here:**
- Model fine-tuning.
- Unrestricted shell or desktop control.
- Executing financial transactions. These are documented as an *always-blocked* policy class in the MVP.
- Mobile clients.
- Multi-tenant SaaS hosting.

## 7. MVP vs Future Scope

Priority labels are used identically in every document:
- **P0** — MVP (4 days).
- **P1** — Post-submission: the next 2–4 weeks, or a Day-4 stretch goal if time allows.
- **P2** — Long-term enterprise.

| Capability area | P0 — MVP | P1 — Post-submission | P2 — Long-term |
|---|---|---|---|
| Orchestration | Supervisor interpret → structured plan → governance check → parallel dispatch → verify → bounded retry/replan; plan preview before run | Plan editing before run; saved workflow templates | Background and scheduled triggers; multi-supervisor delegation |
| Agents | Supervisor, Communication, Scheduler, File & Data, Research, Memory, Governance (deterministic) | Agent performance stats per tool | Custom user-defined agents |
| Integrations | **Gmail** (read, draft, send), **Google Calendar** (free/busy, create event), **Slack** (read channel history, post message), **local file sandbox** (search, read, summarize, move; delete is high-impact), **web research** (search + fetch) | **MCP adapter** with Playwright MCP (headless browser), **Jira**, allowlisted CLI actions | **Microsoft 365**, **Salesforce**, Google Drive, GUI automation drivers |
| Memory | SQLite + vector embeddings; types: Preference, Project, Team, Episode, Feedback; per-user isolation; view, edit and delete | Memory decay and conflict resolution UI | **Cross-device state sync**; org-shared memory with ACLs |
| Adaptive | Run feedback (thumbs up/down + note); similar past successful plans used to inform planning; recommendations from repeated goals | Proactive suggestions on the Dashboard based on time and patterns | Background proactive execution with approval |
| Governance | Roles: Admin, Member, Auditor; YAML policy; risk tiers Read / Write / High-impact; approval bound to an argument hash with expiry; financial class always blocked | Per-integration scope editing UI; approval delegation | SSO/OIDC, org policy sync, DLP |
| Audit | Append-only, hash-chained log; chain-verification indicator; decision-tree view per run | Export (JSON/CSV) | SIEM export |
| Security | OS keyring credentials; token never reaches the renderer; sidecar bound to localhost with a per-launch token | Encrypted-file fallback for headless Linux | Hardware-backed keys |
| Desktop UI | All 9 mandatory screens functional for the MVP flows; Windows primary, Linux supported | Packaged installers | Auto-update |

## 8. Proposed Product Modules

Module names are the controlled vocabulary used in every document.

| ID | Module | Responsibility | Agents / services | Primary screen |
|---|---|---|---|---|
| M-01 | Command & Planning | Goal intake, clarification, plan generation and preview | Supervisor | Command Center |
| M-02 | Orchestration Engine | Dispatch, parallelism, dependency handling, checkpoints, retry/replan | Supervisor | Task Execution Workspace, Orchestration View |
| M-03 | Specialized Agents | Domain reasoning; proposes tool calls only | Communication, Scheduler, File & Data, Research | Workspace |
| M-04 | Tool Registry & Executor | Typed schemas, validation, timeouts, execution, verifiers | — (deterministic) | Integrations Hub (tool list) |
| M-05 | Integrations | Google, Slack, local files, web research (P0); MCP, Jira (P1); M365, Salesforce (P2) | — | Integrations Hub |
| M-06 | Semantic Memory | Store, retrieve, update, isolate memory items | Memory Agent | Semantic Memory |
| M-07 | Governance & Policy | RBAC, risk classification, permission validation | Governance (deterministic) | Settings & Governance |
| M-08 | Approvals (HITL) | Approval requests, edit/approve/reject, expiry, hash binding | Governance | Approval Center |
| M-09 | Audit & Traceability | Hash-chained events, decision trees, verification status | Governance | Audit & Activity Logs |
| M-10 | Adaptive Automation | Feedback, run statistics, recommendations | Supervisor + Memory | Dashboard, Workspace |
| M-11 | Credentials & Security | Keyring storage, OAuth flows, session token | — | Integrations Hub, Settings |
| M-12 | Desktop Shell & Notifications | Electron shell, native notifications, live event streaming | — | All |

## 9. Primary End-to-End Workflows

**Canonical lifecycle.** Every workflow uses this lifecycle, and it will appear as Mermaid in the PRD and the design doc.

```mermaid
flowchart LR
  A[Goal submitted] --> B[Interpret + recall memory]
  B --> C{Ambiguous?}
  C -- yes --> C1[Ask clarifying question] --> B
  C -- no --> D[Structured plan]
  D --> E[Governance pre-check]
  E --> F[Plan preview → user runs]
  F --> G[Parallel dispatch to agents]
  G --> H{High-impact action?}
  H -- yes --> I[Approval request] --> J{Decision}
  J -- approve --> K[Execute]
  J -- reject/expire --> R[Step cancelled]
  H -- no --> K
  K --> L[Verify result]
  L -- failed --> M{Retry budget?}
  M -- yes --> N[Retry / replan] --> G
  M -- no --> O[Step failed]
  L -- ok --> P[Memory update + audit]
  R --> Q[Final report: Succeeded / Partial / Failed / Cancelled]
  O --> Q
  P --> Q
```

**Run states.** These are adopted from the 8-week plan and extended with Partial: CREATED → PLANNING → (CLARIFYING) → PLAN_READY → RUNNING ⇄ WAITING_FOR_APPROVAL / RETRYING → SUCCEEDED | PARTIALLY_SUCCEEDED | FAILED | CANCELLED. SUCCEEDED requires every required step to be verified.

**Primary workflows:**

| ID | Workflow | Persona | Integrations | Demonstrates |
|---|---|---|---|---|
| W-01 | **Flagship demo:** "Set up a 30-min Project Atlas sync with Alex and Sam next week; summarize what changed in #atlas-dev and the Q3 notes folder; email them the agenda and post it in #atlas-dev." | PER-02 | Slack, local files, Calendar, Gmail | Memory recall (team, Alex prefers mornings), 3 parallel reads, agenda synthesis, **3 approvals** (invite, email, Slack post), verification, episode memory |
| W-02 | Cross-application information gathering: "Brief me on unread client emails and #support this week." | PER-01 | Gmail, Slack, web research | Parallel gathering, source references, no side effects (Read tier only, so no approval) |
| W-03 | Meeting scheduling and coordination with a conflict | PER-04 | Calendar, Gmail | Conflict detection, slot suggestions, user choice, invite approval |
| W-04 | Human approval for sensitive actions: approve, edit-then-approve (the argument hash changes, so a re-review is required), reject, expire | PER-01 / PER-03 | Gmail, local files (delete) | Mandatory gates, hash binding, rejection does not count as success |
| W-05 | Administrator governance: connect Google/Slack, assign roles, set the risk policy, verify the audit chain | PER-03 / PER-05 | Google OAuth, Slack token | RBAC, least privilege, a denied tool, audit verification |
| W-06 | Memory and adaptation: a preference is learned, edited and deleted; a repeated weekly goal triggers a recommendation; feedback is captured | PER-01 | — | OBJ-02, OBJ-04 |
| W-07 | Failure and recovery: expired Slack token, Calendar rate limit, tool timeout, retry budget exhausted | PER-01 | Slack, Calendar | Self-correction, honest Partial/Failed status, reconnect prompt |

## 10. PRD Document Outline (`AGENTOS_PRD.md`)

The PRD contains all 34 mandatory sections in the order given in the brief. Planned content for the sections that need it:

| Section | Planned content |
|---|---|
| Document Control and Version History | Version table, status, owners, source list (§2) |
| Executive Summary / Problem Statement / Vision / Mission / Positioning | From §1–§3; PS37 quoted with section references |
| Goals and Objectives | G-01…G-06 mapped to OBJ-01…05 and BI-01…04 |
| Non-Goals | §6 out-of-scope list and P2 items explicitly excluded from the MVP |
| Target Market and Users | Segments → PER-01…05 (pointer to DOC_02) |
| User Problems and Pain Points | §5 table |
| Product Principles | §3, eight principles |
| Functional Requirements | ID groups FR-CMD, FR-ORC, FR-AGT, FR-TOOL, FR-INT, FR-MEM, FR-ADA, FR-GOV, FR-APR, FR-AUD, FR-SEC, FR-UI, FR-ERR, FR-NOT. Roughly 70–90 requirements, each in the mandated 8-field format |
| Non-Functional Requirements | NFR-PERF, REL, SEC, PRIV, USA, A11Y (WCAG 2.2 AA), PORT (Windows/Linux), MAINT, OBS. Measurable thresholds, labelled as targets |
| Hierarchical Multi-Agent Architecture | Mermaid architecture diagram: Electron → FastAPI sidecar → LangGraph supervisor graph → agents → tool executor → integrations; SQLite (checkpoints, memory vectors, audit chain); OS keyring |
| Supervisor and Specialized Agent Responsibilities | One table per agent: inputs, outputs (typed), allowed tools, risk ceiling, failure behaviour. Governance is deterministic; an LLM may explain risk but never authorizes |
| Task Planning and Execution Lifecycle | §9 flowchart, run/step state machines, the plan schema (step: id, agent, tool, args, depends_on, risk_tier, verification) |
| Cross-Application Integration Requirements | Per integration: auth method, scopes, tools, risk tier per tool, verifier, rate limits, priority (Gmail/Calendar/Slack/files/research P0; MCP/Jira/CLI P1; M365/Salesforce/Drive/GUI P2) |
| Semantic Memory Requirements | Memory types, provenance, isolation, retrieval, update/dedup, user controls, "not chat history" rule |
| Adaptive Automation Requirements | Feedback capture, run statistics, plan-reuse, recommendation rules, P1 proactive suggestions |
| Governance and HITL | Risk tier matrix; high-impact list (external email send, Slack post, calendar invite to attendees, file delete, financial = blocked); approval lifecycle (pending, approved, edited, rejected, expired, invalidated) |
| Security and Privacy | Zero-trust rules from the context; secrets; untrusted tool output (prompt-injection handling); data minimization in logs |
| Permissions and RBAC | Role × capability matrix for Admin / Member / Auditor |
| Audit Logging and Traceability | Event schema, hash chain, decision-tree model, verification endpoint |
| Desktop Application Requirements | Nine screens, minimum window size, offline behaviour, notifications |
| Error Handling and Recovery; Notifications and Feedback | Error taxonomy (transient, auth, validation, policy denial, verification failure) with UX treatment for each |
| MVP Scope / Post-MVP Roadmap | §7 table |
| User Stories | US-01…~35, "As a <persona>…", each linked to FR IDs |
| Acceptance Criteria | AC-01…AC-10 from the context, plus Given/When/Then criteria per P0 requirement |
| Success Metrics and KPIs | Valid-plan rate, verified task-completion rate on a fixed benchmark, approval-enforcement rate (target 100% of negative tests), recovery rate, median latency, memory retrieval precision on a seeded set, human interventions per run. BI-01/03 measurement protocol, labelled *not yet measured* |
| Dependencies and Constraints; Risks and Mitigation; Open Questions | From §14–§15 |

**Rules that apply across the PRD:**
- Every requirement includes an **Implementation Status** field. All start as `Proposed`.
- Every requirement cites its objective, e.g. `[OBJ-05]`.

## 11. User Personas and Journeys Outline (`AGENTOS_USER_PERSONAS_AND_JOURNEYS.md`)

**Research approach.** The document opens with a "design personas from documented assumptions" disclaimer: no interviews, no statistics, nothing fabricated as research. It lists the assumptions, tagged A-xx.

**Personas.** PER-01 to PER-05, each with all 12 required fields. Primary personas get detailed profiles; secondary personas get condensed ones. The document also includes:
- User Segments.
- Goals, Motivations, Pain Points, Technical Proficiency and Current Workflows, as cross-persona comparison tables.
- Expected Benefits.
- Persona-to-Feature mapping (persona × module M-01…M-12).

**Journey maps.** J-01 to J-07 map one-to-one to W-01…W-07. Each covers all 16 required fields and includes:
- A stage table (Trigger → Intent → Plan → Execute → Approve → Verify → Outcome).
- A Mermaid sequence diagram showing User, Supervisor, agents, Governance, tools and apps.
- An emotional-curve note, labelled as a design hypothesis.
- Failure scenarios.

The four journeys the brief requires are J-01 (goal submission and multi-agent execution), J-02 (gathering and summarization), J-03 (scheduling and communication) and J-04 (human approval).

**Critical user flows.** Step-level flows: first launch and profile, connect Google, connect Slack, submit goal, run plan, approve/reject/edit, recover from failure, edit or delete a memory, verify the audit chain.

**Edge cases.** About 20 are planned, including:
- Ambiguous recipients.
- Two "Alex" contacts in memory.
- A timezone mismatch.
- Approval expiring while the user is away.
- Arguments edited after approval.
- A token revoked mid-run.
- Prompt injection inside an email body.
- A deleted memory still referenced.
- Concurrent runs.
- Offline launch.
- A Member trying an Admin-only tool.
- Rejection of one action in a three-action batch.

**Accessibility.** Keyboard-only approval, screen-reader announcements of agent progress, status that never relies on colour alone, and reduced motion.

**UX opportunities.** Ideas for the roadmap, labelled P1/P2.

## 12. Design and Wireframes Document Outline (`AGENTOS_DESIGN_WIREFRAMES_AND_PROTOTYPES.md`)

All 24 mandatory sections are included. Key planned content:

**Platform constraints.**
- Electron desktop, Windows 11 primary and Linux supported.
- Minimum window 1024×700; reference layout 1440×900.
- Works offline for local views.
- Native OS notifications for approvals.

**Information architecture and navigation.**
- A Mermaid IA tree.
- A persistent left sidebar: Dashboard, Command Center, Runs (Workspace / Orchestration), Approvals (with a badge), Memory, Integrations, Audit, Settings & Governance.
- A global command bar (Ctrl/Cmd+K) for submitting goals.
- A profile and role switcher.

**Layout.** App shell with sidebar, top bar (status, notifications, role), main pane and contextual right drawer for step details.

**Design system foundations.**
- Tokens for colour, spacing, radius, elevation and motion.
- Light and dark themes.
- Inter + JetBrains Mono, bundled locally under the SIL OFL licence (no CDN).
- An 8-pt spacing scale.
- **Semantic status palette:** queued, running, waiting-approval, retrying, verifying, succeeded, partial, failed, cancelled, skipped.
- **Risk palette:** Read, Write, High-impact.
- Every status pairs an icon with a text label.

**Reusable components.** Goal composer, plan step card, agent chip, risk badge, status pill, approval card (diff/preview of the exact payload), timeline event, DAG node, memory item card, integration card, audit row with chain indicator, policy rule row, empty/loading/error templates, toast, confirm dialog.

**Screen inventory.** SCR-01…SCR-09 plus supporting screens SCR-S1 (first-run/profile), SCR-S2 (connect integration modal), SCR-S3 (approval detail/edit modal), SCR-S4 (step detail drawer).

**Low-fidelity wireframes.** An ASCII wireframe for **every** mandatory screen, with realistic Project Atlas sample data, plus separate wireframes for the key states.

**High-fidelity specifications.** Per-screen measurements, tokens and component usage.

**Interactive prototype.** The local HTML prototype (§13), its flows and its transitions.

**Interaction and state specifications.** State tables for run, step and approval, as Mermaid state diagrams. Coverage:
- Responsive behaviour at three width bands.
- Accessibility.
- Empty, loading, error, approval and agent-execution states.

**Handoff.** Component-to-React mapping, token JSON, the API events each screen consumes (proposed), and the screen-to-requirement trace.

**Design rules:**
- High-impact actions are never shown as auto-approved; the approve button always requires an explicit click.
- Agent activity is narrated in plain language, e.g. "Scheduler is checking Alex's and Sam's calendars for next week."

## 13. Required Screens and Interactions

| ID | Screen | Purpose | Key interactions | States to show |
|---|---|---|---|---|
| SCR-01 | Dashboard | Overview: active runs, pending approvals, recent activity, recommendations, integration health | Open a run; jump to approvals; accept or dismiss a recommendation | Empty (first run), loading, normal, degraded integration |
| SCR-02 | AgentOS Command Center | Submit an NL goal; clarification; plan preview | Type goal → Plan; answer clarification; inspect plan steps (agent, tool, risk); **Run plan** / Cancel | Idle, planning (skeleton), clarifying, plan ready, plan rejected by policy |
| SCR-03 | Task Execution Workspace | Per-run timeline of supervisor decisions, step progress and results; final report; feedback | Expand step → drawer (inputs, outputs, verification, audit IDs); retry a failed step; rate the run | Running, waiting approval, retrying, partial, failed, succeeded |
| SCR-04 | Agent Activity & Orchestration View | DAG of steps and agents with dependencies and live status; parallel lanes | Hover/click nodes; filter by agent; toggle Timeline ↔ Graph | Live, completed, failed node, blocked node |
| SCR-05 | Integrations Hub | Connect or disconnect apps, auth status, scopes, tool list with risk tiers | Connect Google (OAuth), connect Slack (token), revoke, view tools; roadmap apps shown as "Not available in MVP" | Not connected, connecting, connected, expired token, error |
| SCR-06 | Semantic Memory | Browse and search memory by type; provenance; edit/delete; add | Semantic search; filter by type; edit; delete with confirm; see "used in runs" | Empty, results, no match, deleted |
| SCR-07 | Approval Center | Queue of pending approvals with an exact payload preview | Approve, Edit → re-review, Reject (reason); bulk is **disabled** for high-impact | Pending, approved, rejected, expired, invalidated |
| SCR-08 | Audit & Activity Logs | Immutable event log, decision tree per run, chain verification | Filter by run, agent or event; expand a decision tree; **Verify chain**; export (P1) | Verified chain, broken-chain alert, empty, loading |
| SCR-09 | Settings & Governance | Preferences, roles, policies (risk tiers per tool), approval expiry, memory retention, security | Change a role (Admin only); edit a tool's risk tier; Members see these read-only | Admin view, Member read-only, Auditor view, save error |

**HTML prototype plan** (`docs/product/prototype/`):
- **Format.** Vanilla HTML/CSS/JS with no dependencies, no CDN and no build step, split into `index.html`, `styles.css`, `data.js`, `screens.js` and `flow.js`. Sample data is Project Atlas.
- **Navigation.** Hash routing across all nine screens and four supporting screens.
- **Scripted primary flow.** Submit W-01 → planning → plan preview → run → three parallel steps animate → three approval requests → approve, edit or reject → verification → **Partially succeeded** (when one action is rejected) or **Succeeded**.
- **State switcher.** A panel for viewing the empty, loading, error and approval states of each screen.
- **Labelling.** A permanent banner reads "Design prototype — sample data, no real agents or integrations", so it is never mistaken for product functionality.
- **Viewing.** It opens directly from disk in a browser. Publishing it as a private Claude artifact for easy viewing is optional and happens only if the user wants it.

## 14. Assumptions and Open Decisions

**Assumptions** (documented in the docs as A-xx):

| ID | Assumption |
|---|---|
| A-01 | MVP users run AgentOS on their own machine; identity uses local profiles with assigned roles. SSO is P2 |
| A-02 | Demo uses a dedicated Google test account (OAuth consent in Testing mode) and a free Slack workspace the developer owns; synthetic Project Atlas data |
| A-03 | One LLM provider is configured through a provider-agnostic interface; the provider is not fixed (see D-01) |
| A-04 | Personas and journeys are hypotheses, not research findings |
| A-05 | BI-01/BI-03 figures are PS37 targets; the MVP does not claim to achieve them |
| A-06 | "Cross-device state history" is satisfied in the MVP by durable local history; sync is P2 |
| A-07 | All outbound messages (email send, Slack post, invitations with attendees) are high-impact in the MVP; drafts are Write tier |

**Open decisions.** Each gets a documented default so writing can proceed; the user can override any of them.

| ID | Decision | Proposed default |
|---|---|---|
| D-01 | LLM provider and model | Provider-agnostic; docs name candidates (Claude Sonnet/Haiku 5.5, Gemini Flash, Groq) with no commitment |
| D-02 | Auto-run plans that contain only Read-tier steps | Off by default; user setting |
| D-03 | Approval expiry | 15 minutes; configurable by Admin |
| D-04 | Roles | Admin, Member, Auditor |
| D-05 | Memory retention | Indefinite until deleted; Episode items summarized, not stored verbatim |
| D-06 | Save the PS37 text and the context JSON under `docs/product/reference/` | Yes |
| D-07 | Publish the HTML prototype as a private artifact | Only if the user asks |
| D-08 | Web search provider for the Research Agent *(added during PRD authoring)* | Tavily free tier if a key is available, otherwise a DuckDuckGo-based library; verify the terms of use |

## 15. Risks and Dependencies

| Risk | Impact | Mitigation |
|---|---|---|
| Docs over-scope a 4-day solo MVP | Implementation misses AC-01…10 | Strict P0/P1/P2 labels; P0 limited to W-01…W-07 needs |
| Docs drift from what gets built | Unverified claims at submission | Implementation Status field per requirement; Day-4 claim audit (§16) |
| Fabricated research or metrics | Credibility and integrity | Assumption labels; KPIs stated as targets; "not measured" wording |
| Terminology inconsistency across 5 files | Traceability breaks | Controlled vocabulary (Appendix A); scripted ID cross-check |
| Prototype mistaken for the product | Violates the "no fake agent activity" rule | Permanent banner; kept in `docs/`, not `app/` |
| Mermaid syntax errors (no CLI installs allowed) | Diagrams fail to render | Conservative syntax; visual check in a Markdown preview |
| Integration constraints (Google Testing-mode refresh tokens expire after 7 days; Slack scopes) | Demo breaks | Documented in the PRD dependencies, with a re-auth flow (W-07) |

**Dependencies:**
- The PRD feeds both the personas/journeys document (feature names) and the design document (requirements per screen).
- Journeys feed design (flows and states).
- All three feed traceability.
- Authoring order is therefore **PRD → Personas & Journeys → Design (+ prototype) → Traceability → Plan v1.0 finalize**.

## 16. Four-Day Documentation Execution Schedule

Documentation is front-loaded so implementation can start against it on Day 1.

| Day | Documentation work |
|---|---|
| Day 1 (start) | Phase 2: write all five deliverables and the prototype in one session; validate (§17); **user review** |
| Day 1 (end) – Day 2 | Freeze IDs; set Implementation Status as features land (Proposed → In progress → Implemented → Verified) |
| Day 3 | Update the PRD with real integration constraints found (scopes, rate limits); swap in real screenshots where screens exist; note deviations |
| Day 4 | **Claim audit:** every "Implemented/Verified" status must be backed by a test or demo evidence. Update the traceability MVP column; produce the README, architecture doc and demo script from these docs |

## 17. Quality and Acceptance Checklist

- [ ] All 5 files exist in `docs/product/`, plus `prototype/` (and `reference/` if D-06 is kept).
- [ ] Every mandatory section heading of every document is present (scripted check).
- [ ] OBJ-01…05 and all PS37 sub-capabilities (including team hierarchies, cross-device state, CLI/GUI/browser, proactive, decision trees) are each mapped to at least one requirement with a P-label.
- [ ] Every P0 requirement is specific, testable and has acceptance criteria in the 8-field format.
- [ ] Every major PRD capability maps to at least one journey; every journey to at least one screen; every screen to at least one requirement (scripted cross-check).
- [ ] At least 3 personas (5 planned) and at least 4 journeys (7 planned), each with all required fields.
- [ ] A wireframe exists for all 9 mandatory screens, with the empty, loading, error and approval states.
- [ ] The prototype covers submission → plan → execution → approval → completion; it opens offline with no console errors; it carries the banner.
- [ ] Human approval gates appear in the PRD, J-04 and SCR-07, plus the flagship flow; nothing high-impact is ever shown as auto-approved.
- [ ] No fabricated research, metrics or implementation claims; BI-01/03 labelled as targets.
- [ ] MVP is realistic: P0 fits the 4-day plan from the architecture proposal.
- [ ] No application source code, no installs, no commits; `git status` shows only `docs/`.

## Appendix A — Controlled Vocabulary (applies to all documents)

| Term | Meaning |
|---|---|
| Goal | The user's natural-language objective |
| Run | One execution of a goal (has a run state) |
| Plan / Step | Structured decomposition; a step is assigned to one agent and optionally one tool |
| Agent | Supervisor, Communication, Scheduler, File & Data, Research, Memory, Governance |
| Tool | A registered, typed operation (e.g. `gmail.send_message`) |
| Integration | A connected application (Google Workspace, Slack, …) |
| Action | A tool call with side effects |
| Risk tier | Read, Write, High-impact (plus Blocked for financial in the MVP) |
| Approval request | A pending human decision bound to an action's argument hash |
| Policy / Role | Governance rules / Admin, Member, Auditor |
| Memory item | Preference, Project, Team, Episode or Feedback |
| Verification | A post-action check against the integration's real state |
| Audit event / Decision tree | An immutable record / the per-run tree of supervisor decisions |
| Workflow / Recommendation | A recurring goal pattern / a suggestion derived from history |

**ID conventions:** OBJ-, BI-, PB-, G-, FR-<AREA>-nn, NFR-<AREA>-nn, US-nn, AC-nn, PER-nn, J-nn, W-nn, SCR-nn / SCR-Sn, M-nn, A-nn, D-nn.

---

