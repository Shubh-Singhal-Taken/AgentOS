# AgentOS: User Personas and User Journeys

| Field | Value |
|---|---|
| Document | `docs/product/AGENTOS_USER_PERSONAS_AND_JOURNEYS.md` (DOC_02) |
| Version | 1.0 · 2026-11-30 · Approved baseline |
| Related | `AGENTOS_PRD.md` (requirement IDs FR-*, NFR-*, US-*), `AGENTOS_DESIGN_WIREFRAMES_AND_PROTOTYPES.md` (screen IDs SCR-*), `AGENTOS_REQUIREMENTS_TRACEABILITY.md` |
| Implementation status | Nothing is implemented. The journeys describe the **intended** MVP experience; P1 and P2 elements are labelled where they appear |

## 1. Research Approach and Assumptions

> **Research integrity statement.** **No user research has been conducted** for AgentOS: no interviews, surveys, usability tests or analytics. The personas and journeys below are **design personas built from documented assumptions**. They draw on three sources: the problem described in Problem Statement 37, the project context, and common, publicly understood knowledge-work patterns. They contain no quotes, statistics or findings presented as evidence. They are hypotheses to be validated once AgentOS can be put in front of real users.

**Method:**
1. Extract the user problems from PS37 (PB-1 fragmentation, PB-2 manual overhead, PB-3 brittle automation) and the governance needs (OBJ-05).
2. Derive user segments that experience those problems differently: individual contributors, coordinators, governors and reviewers.
3. Build one persona per segment, with goals and frustrations drawn **directly from the PS37 problem text**.
4. Write journeys that exercise every P0 capability in the PRD, including failure, retry and approval paths.
5. Map each journey to its requirements and screens so the documents stay consistent.

**Assumptions:**

| ID | Assumption |
|---|---|
| A-01 | MVP users run AgentOS on their own machine; identity uses local profiles with roles. SSO is P2 |
| A-02 | The demo uses a dedicated Google test account and a Slack workspace the developer controls, with synthetic *Project Atlas* data |
| A-04 | The personas and journeys are hypotheses, not research findings |
| A-07 | All outbound messages (email send, Slack post, invitations with attendees) are High-impact in the MVP; drafts are Write tier |
| A-08 | Users are comfortable typing a goal in English and reviewing a structured plan |
| A-09 | Users already have Google Workspace and Slack accounts. Microsoft 365, Jira and Salesforce users are served only by the roadmap |

**Sample data.** All of it is synthetic. Names are fictional and email addresses use the reserved `example.com` domain.
- **Project:** Atlas, a beta launch planned for Q1 2027.
- **Slack workspace:** "Atlas Labs (demo)", with channels `#atlas-dev` and `#support`.
- **Sandbox folder:** `~/AgentOS-Sandbox/Atlas/` containing `Q3-notes/q3-retro.md`, `Q3-notes/roadmap-q3.docx` and `open-issues.csv`.
- **Team:**

| Person | Role | Location (time zone) | Notes |
|---|---|---|---|
| Daniel Okafor | Engineering Project Lead | Bengaluru (Asia/Kolkata) | — |
| Alex Chen | Design Lead | London (Europe/London) | Prefers mornings, 09:00–12:00 local |
| Sam Patel | Backend Engineer | Bengaluru | Reports to Daniel |

Persona text uses they/them pronouns.

## 2. User Segments

| Segment | Description | Primary problems (PS37) | Personas | MVP role |
|---|---|---|---|---|
| S1 Individual contributors | Analysts, engineers and specialists who gather information and produce outputs across apps | PB-1, PB-2 | PER-01 | Member |
| S2 Coordinators | Team leads, project managers and assistants whose work is aligning people, time and information | PB-2 (scheduling, cross-channel summaries) | PER-02, PER-04 | Member |
| S3 Governors | IT and workspace administrators accountable for access, risk and policy | OBJ-05 governance | PER-03 | Admin |
| S4 Reviewers | Compliance and audit staff who verify what automated systems did | OBJ-05 (audit, decision trees) | PER-05 | Auditor |

## 3. Primary User Personas

### PER-01: Maya Fernandes, Individual Knowledge Worker

| Field | Detail |
|---|---|
| **Persona Name** | Maya Fernandes |
| **Role** | Product Analyst on Project Atlas (Member role) |
| **Background** | Works on product analytics and customer feedback; relays information between customers (email), the team (Slack) and documents (local notes and spreadsheets) |
| **Goals** | Get fast, reliable summaries of what changed; turn documents into structured facts; send clear updates without errors |
| **Motivations** | Spend time on analysis rather than gathering; be the person who "always knows the latest"; avoid mistakes in external communication |
| **Frustrations** | Copying between apps; re-reading long threads; automations that break silently; assistants that "sound confident" but are wrong |
| **Pain Points** | PB-1 context switching across Gmail, Slack and files; PB-2 manual summarization and data extraction; worry about an AI sending something wrong |
| **Technology Usage** | Daily: Gmail, Google Calendar, Slack, spreadsheets, local Markdown and DOCX files; comfortable with chat assistants; no programming |
| **Behaviours** | Starts the day by catching up on email and Slack; keeps notes in local folders; double-checks anything outbound |
| **Needs** | Plain-language task entry; a visible plan; source-linked summaries; an exact preview before anything is sent; honest failure messages; control over what is remembered |
| **Expected Outcomes** | Catching up takes minutes, not an hour (a target; not measured); no unreviewed outbound messages; preferences remembered |
| **Relevant AgentOS Features** | Command Center (FR-CMD-01…05); Communication, File & Data and Research agents (FR-AGT-01, 03, 04); Approval Center (FR-APR-*); Semantic Memory (FR-MEM-05, 07); feedback (FR-ADA-02) |

### PER-02: Daniel Okafor, Team Lead / Project Manager

| Field | Detail |
|---|---|
| **Persona Name** | Daniel Okafor |
| **Role** | Engineering Project Lead for Project Atlas (Member role) |
| **Background** | Leads a cross-functional team spread over two time zones (Bengaluru and London); runs weekly syncs and status updates |
| **Goals** | Book multi-person meetings quickly; produce agendas and status briefs from scattered sources; keep the team informed in Slack and email |
| **Motivations** | Unblock the team; reduce coordination overhead (PS37 BI-03 target); look prepared in every meeting |
| **Frustrations** | Back-and-forth over meeting times; reconstructing "what happened this week" from Slack and notes; repeating the same weekly routine by hand |
| **Pain Points** | PB-2 multi-stakeholder scheduling and cross-channel summarization; PB-1 fragmented team context; time-zone arithmetic |
| **Technology Usage** | Heavy Google Calendar and Slack user; Gmail for external and formal communication; local project notes |
| **Behaviours** | Prepares the weekly sync every Monday; delegates readily but checks outbound communication; values knowing *who is doing what* |
| **Needs** | AgentOS knows the team (roles, time zones, handles, preferences); parallel gathering; slot suggestions; a single review point for all outbound actions; recurring-task shortcuts |
| **Expected Outcomes** | A weekly sync booked, with an agenda emailed and posted, in one goal and three approvals; recurring preparation suggested automatically |
| **Relevant AgentOS Features** | Supervisor planning and parallel execution (FR-ORC-03); Scheduler Agent (FR-AGT-02); Team memory (FR-MEM-03); Orchestration View (FR-UI-05); recommendations (FR-ADA-04, 05) |

### PER-03: Arjun Mehta, Enterprise / Workspace Administrator

| Field | Detail |
|---|---|
| **Persona Name** | Arjun Mehta |
| **Role** | IT and Workspace Administrator (Admin role) |
| **Background** | Responsible for which tools the team may connect and for keeping access least-privilege; answers to security and compliance |
| **Goals** | Allow productivity automation without unsafe side effects; set clear rules; be able to prove what happened |
| **Motivations** | Enable the team while staying audit-ready; avoid being the blocker; zero-trust by default |
| **Frustrations** | Opaque AI tools with broad permissions; no way to stop an automation from emailing externally; logs that can be edited |
| **Pain Points** | OBJ-05 gaps: no RBAC, no approval gates, no tamper-evident audit in typical automation tools |
| **Technology Usage** | Admin consoles, OAuth scope review, policy files; technically proficient; reads YAML and logs |
| **Behaviours** | Reviews scopes before granting; starts deny-by-default; spot-checks audit trails |
| **Needs** | Per-tool risk tiers; mandatory approvals; Blocked financial actions; role assignment; minimal scopes; a verifiable audit chain; tokens kept out of the UI and logs |
| **Expected Outcomes** | A policy they can read and version; evidence that no High-impact action ran without approval; a chain that verifies |
| **Relevant AgentOS Features** | Settings & Governance (FR-UI-10, FR-GOV-*); Integrations Hub (FR-UI-06, FR-SEC-06); approvals (FR-APR-01, 04); audit (FR-AUD-*); credential security (FR-SEC-01, 02) |

## 4. Secondary User Personas

### PER-04: Lena Hoffmann, Executive Assistant / Operations Coordinator

| Field | Detail |
|---|---|
| **Persona Name** | Lena Hoffmann |
| **Role** | Operations Coordinator supporting leadership (Member role) |
| **Background** | Schedules many meetings for others, prepares briefs and sends follow-ups |
| **Goals** | Conflict-free scheduling across time zones; consistent follow-up emails |
| **Motivations** | Reliability; saving leadership time |
| **Frustrations** | Double-bookings; late discovery of conflicts; copy-pasted follow-ups |
| **Pain Points** | PB-2 multi-stakeholder scheduling |
| **Technology Usage** | Calendar and email power user; Slack occasionally |
| **Behaviours** | Proposes several options; confirms before sending invitations |
| **Needs** | Conflict detection with alternatives; slot options that respect preferences; invitation approval; delegation (P1) |
| **Expected Outcomes** | One review step per meeting instead of an email thread |
| **Relevant AgentOS Features** | Scheduler Agent (FR-AGT-02); approvals (FR-APR-02, 03); approval delegation (FR-GOV-10, P1) |

### PER-05: Tomás Rivera, Compliance / Audit Reviewer

| Field | Detail |
|---|---|
| **Persona Name** | Tomás Rivera |
| **Role** | Compliance reviewer (Auditor role, read-only) |
| **Background** | Reviews whether automated actions followed policy |
| **Goals** | Reconstruct any run; confirm the records haven't been altered |
| **Motivations** | Defensible evidence |
| **Frustrations** | Logs without context; editable records; no link between a decision and the action it led to |
| **Pain Points** | Missing "auditable agent decision trees" (PS37 BI-04) |
| **Technology Usage** | Audit tools, spreadsheets; moderate technical skill |
| **Behaviours** | Samples runs; verifies integrity; exports evidence |
| **Needs** | Decision tree per run; filters; chain verification; export (P1) |
| **Expected Outcomes** | A run reconstructed in minutes, with a verified chain |
| **Relevant AgentOS Features** | Audit & Activity Logs (FR-UI-09, FR-AUD-01…06); export (FR-AUD-08, P1) |

## 5. User Goals

| Persona | Primary goal | Secondary goals |
|---|---|---|
| PER-01 Maya | Catch up and act on cross-app information quickly and accurately | Structured extraction from documents; safe outbound communication |
| PER-02 Daniel | Coordinate team meetings and status with minimal overhead | Team context remembered; recurring routines automated |
| PER-03 Arjun | Enable automation under enforceable, least-privilege governance | Provable audit trail; credential safety |
| PER-04 Lena | Conflict-free scheduling and consistent follow-ups | Delegated approvals (P1) |
| PER-05 Tomás | Verify what automated systems did | Exportable evidence (P1) |

## 6. User Motivations

| Persona | Intrinsic | Extrinsic |
|---|---|---|
| PER-01 | Focus on meaningful work; competence | Being the reliable source of information |
| PER-02 | Helping the team move | Delivery speed (the BI-03 target) |
| PER-03 | Doing security right | Compliance and audit-readiness |
| PER-04 | Craft in coordination | Leadership satisfaction |
| PER-05 | Integrity | Defensible findings |

## 7. Pain Points

| Pain point | PER-01 | PER-02 | PER-03 | PER-04 | PER-05 | PS37 link |
|---|---|---|---|---|---|---|
| Context switching across apps | ●●● | ●●● | ● | ●● | — | PB-1 |
| Manual summarization and extraction | ●●● | ●● | — | ● | — | PB-2 |
| Multi-stakeholder scheduling | ● | ●●● | — | ●●● | — | PB-2 |
| Brittle automation, silent failure | ●● | ●● | ●● | ● | ● | PB-3 |
| Fear of unreviewed AI actions | ●● | ●● | ●●● | ●● | ●● | OBJ-05 |
| No trustworthy audit trail | — | ● | ●●● | — | ●●● | OBJ-05, BI-04 |

● to ●●● is the *assumed* severity, a design hypothesis rather than a measurement.

## 8. Technical Proficiency

| Persona | Level | Implications for design |
|---|---|---|
| PER-01 | Medium: confident app user, no coding | Plain-language plan and status; no jargon; clear risk labels |
| PER-02 | Medium–high | Values the Orchestration View and parallel lanes; wants detail on demand |
| PER-03 | High | Policy editing, scopes, chain verification; tolerates technical detail in Settings |
| PER-04 | Medium | Approval previews must be very clear (attendees, times in each time zone) |
| PER-05 | Medium | Readable decision trees; filters; plain explanations of the hash chain |

## 9. Current Workflows

The "before AgentOS" picture is assumed, not observed.

| Persona | Typical current workflow | Where it breaks |
|---|---|---|
| PER-01 | Open Gmail → scan unread → open Slack → scroll channels → open local notes → copy into a doc → write a summary → email it | Many app switches; missed messages; copy errors |
| PER-02 | Check three calendars by hand → message the team in Slack to agree a time → create the event → assemble an agenda from Slack and notes → email and post it | Time-zone mistakes; slow back-and-forth; the same routine every week |
| PER-03 | Review vendor scopes → grant broadly to "make it work" → hope logs exist | Over-privilege; no approval gates; logs can be changed |
| PER-04 | Juggle invitations; fix double-bookings after the fact | Late conflict discovery |
| PER-05 | Request logs from IT; correlate by hand | Missing linkage; no integrity guarantee |

## 10. Expected AgentOS Benefits

These are **expected** benefits. None has been measured. BI-01 and BI-03 are PS37 targets measured with the PRD §31 protocol.

| Persona | Expected benefit | Enabled by |
|---|---|---|
| PER-01 | One goal replaces a multi-app routine; source-linked summaries; exact previews before sending | FR-CMD-*, FR-AGT-01/03/04, FR-APR-02 |
| PER-02 | Meeting, agenda, email and post handled in one plan with three approvals; team context remembered; recurring preparation suggested | FR-ORC-03, FR-AGT-02, FR-MEM-03, FR-ADA-05 |
| PER-03 | Deny-by-default policy, mandatory approvals, minimal scopes, verifiable audit | FR-GOV-*, FR-APR-*, FR-SEC-*, FR-AUD-* |
| PER-04 | Conflicts surfaced with alternatives before any invitation goes out | FR-AGT-02, FR-APR-01 |
| PER-05 | Decision trees and chain verification | FR-AUD-03…05 |

## 11. Persona-to-Feature Mapping

Module IDs follow the documentation plan §8. ● marks a primary user and ○ a secondary user.

| Module | PER-01 | PER-02 | PER-03 | PER-04 | PER-05 |
|---|---|---|---|---|---|
| M-01 Command & Planning | ● | ● | ○ | ● | — |
| M-02 Orchestration Engine | ○ | ● | — | ○ | ○ |
| M-03 Specialized Agents | ● | ● | — | ● | — |
| M-04 Tool Registry & Executor | — | — | ● | — | ○ |
| M-05 Integrations | ○ | ○ | ● | ○ | — |
| M-06 Semantic Memory | ● | ● | ○ | ○ | — |
| M-07 Governance & Policy | — | — | ● | — | ● |
| M-08 Approvals (HITL) | ● | ● | ● | ● | ○ |
| M-09 Audit & Traceability | ○ | ○ | ● | — | ● |
| M-10 Adaptive Automation | ● | ● | — | ○ | — |
| M-11 Credentials & Security | — | — | ● | — | ○ |
| M-12 Desktop Shell & Notifications | ● | ● | ● | ● | ● |

## 12. User Journey Maps

Each journey Jn corresponds to workflow W-0n in the documentation plan §9. Screen IDs are defined in the design document. "Emotional curve" notes are **design hypotheses**.

---

### J-01: Natural-Language Goal Submission and Multi-Agent Execution (flagship, W-01)

| Field | Detail |
|---|---|
| **Journey Name** | Book the weekly Project Atlas sync, with an agenda, in one goal |
| **Persona** | PER-02 Daniel Okafor (Member) |
| **Trigger** | Monday planning: the weekly sync for next week isn't booked yet |
| **User Goal** | Meeting booked with Alex and Sam, an agenda built from this week's Slack and notes, emailed and posted, without opening four apps |
| **Preconditions** | Google and Slack connected (SCR-05); the bot is in #atlas-dev; the sandbox points to `~/AgentOS-Sandbox/Atlas/`; Team memory contains Alex and Sam; the preference "Alex prefers mornings" exists |
| **Journey Stages** | 1 Submit → 2 Interpret and recall → 3 Plan preview → 4 Parallel gathering → 5 Synthesis → 6 Approvals → 7 Execute and verify → 8 Report, feedback and memory |
| **User Actions** | Types the goal; reviews the plan; clicks **Run plan**; reviews three approvals (event, email, Slack post); approves; rates the run |
| **System Responses** | Shows the interpretation and the memory used; a 9-step plan with risk badges and "3 approvals needed"; live progress; approval cards with exact payloads; verification ticks; a final report with event, message and Slack links |
| **Agent Responsibilities** | Supervisor: interpret, plan, route, report · Memory: recall S1, save S9 · Communication: read Slack S2, compose S5, email S7, post S8 · File & Data: summarize notes S3 · Scheduler: free/busy S4, create event S6 · Governance: tiers, approvals, audit |
| **Applications Involved** | Slack, local files, Google Calendar, Gmail, the LLM provider |
| **Touchpoints** | SCR-02 Command Center → SCR-03 Workspace / SCR-04 Orchestration View → SCR-07 Approval Center (OS notification) → SCR-03 report → SCR-06 Memory (new Episode) |
| **Pain Points** | Waiting for three separate approvals may feel slow; the time-zone display must be unambiguous |
| **Opportunities** | Show each slot in each attendee's local time; group the three approvals from one run (each still needs its own click); suggest "Make this a weekly workflow" (FR-ADA-04) |
| **Failure Scenarios** | Slack token expired at S2 → *Reconnect and retry* while S3 and S4 continue (FR-ERR-02) · No common slot → Scheduler widens the window once, then asks · Daniel rejects the Slack post → run ends **Partially succeeded** · Email verification fails → S7 FAILED, never shown as sent |
| **Approval Requirements** | S6 `calendar.create_event` with attendees (High-impact); S7 `gmail.send_message` (High-impact); S8 `slack.post_message` (High-impact). Each is bound to its own payload hash |
| **Expected Outcome** | Run **Succeeded**: event on Tue 8 Dec 2026, 10:00–10:30 GMT (15:30–16:00 IST); email in SENT; message in #atlas-dev; Episode saved; audit chain verifies |

| # | Stage | User action | System response | Agent(s) | App | Screen |
|---|---|---|---|---|---|---|
| 1 | Submit | Types the goal and presses **Plan** (Ctrl+Enter) | Run RUN-0142 created; "Planning…" skeleton | — | — | SCR-02 |
| 2 | Interpret and recall | — | Shows: Alex Chen (London), Sam Patel (Bengaluru), next week, 30 min, #atlas-dev, Q3-notes; "Context used: 4 memories" | Supervisor, Memory | LLM, memory | SCR-02 |
| 3 | Plan preview | Reviews 9 steps, risk badges and "3 approvals needed"; clicks **Run plan** | Governance pre-check passes; run → RUNNING | Supervisor, Governance | — | SCR-02 |
| 4 | Parallel gathering | Watches (optional) | S2, S3 and S4 run side by side with plain-language lines ("Communication is reading #atlas-dev for the last 7 days") | Communication, File & Data, Scheduler | Slack, files, Calendar | SCR-03, SCR-04 |
| 5 | Synthesis | — | S5 agenda drafted from S2 and S3, with source links; best slot chosen inside Alex's preference | Communication, Scheduler | LLM | SCR-03 |
| 6 | Approvals | Gets an OS notification; opens the Approval Center; reviews the event, email and post; approves each | Each approval → APPROVED (hash bound) | Governance | — | SCR-07 |
| 7 | Execute and verify | — | Event created → `events.get` ✓; email sent → found in SENT ✓; post → `ts` found ✓ | Scheduler, Communication, executor | Calendar, Gmail, Slack | SCR-03 |
| 8 | Report and feedback | Reads the report; clicks 👍 | Final status **Succeeded**; links; metrics; Episode and Suggested memory | Supervisor, Memory | — | SCR-03, SCR-06 |

```mermaid
sequenceDiagram
  actor U as Daniel
  participant UI as Desktop UI
  participant SUP as Supervisor
  participant MEM as Memory Agent
  participant COM as Communication
  participant FIL as File and Data
  participant SCH as Scheduler
  participant GOV as Governance
  participant EXE as Tool Executor
  U->>UI: Submit goal
  UI->>SUP: Create run RUN-0142
  SUP->>MEM: Recall Atlas, team and preferences
  MEM-->>SUP: 4 memory items
  SUP->>GOV: Pre-check 9-step plan
  GOV-->>SUP: OK, 3 approvals needed
  SUP-->>UI: Plan preview
  U->>UI: Run plan
  par Parallel gathering
    SUP->>COM: S2 read atlas-dev
    COM->>EXE: slack.read_channel_history
  and
    SUP->>FIL: S3 summarize Q3 notes
    FIL->>EXE: files.search and files.read
  and
    SUP->>SCH: S4 find slots
    SCH->>EXE: calendar.query_freebusy
  end
  SUP->>COM: S5 compose agenda
  SCH->>GOV: Propose S6 create event
  COM->>GOV: Propose S7 send email and S8 post
  GOV-->>UI: 3 approval requests
  U->>UI: Approve each
  UI->>GOV: Decisions with payload hashes
  GOV->>EXE: Execute S6, S7, S8
  EXE-->>SUP: Results and verifications passed
  SUP->>MEM: S9 save Episode
  SUP-->>UI: Final report, Succeeded
```

*Emotional curve (hypothesis):* curiosity at submission → reassurance at the plan preview → engagement during parallel progress → a brief friction peak at the three approvals → relief and trust at verified completion.

---

### J-02: Cross-Application Information Gathering and Summarization (W-02)

| Field | Detail |
|---|---|
| **Journey Name** | Morning catch-up brief |
| **Persona** | PER-01 Maya Fernandes (Member) |
| **Trigger** | Start of the workday |
| **User Goal** | A single brief of unread client emails and this week's #support activity, plus one researched answer, with links to every source |
| **Preconditions** | Google and Slack connected; the bot is in #support; a web search provider is configured (D-08) |
| **Journey Stages** | 1 Submit → 2 Plan (all Read tier) → 3 Parallel gathering → 4 Synthesis → 5 Brief and feedback |
| **User Actions** | Types "Brief me on unread client emails and #support this week, and check what the latest Gmail API sending limit is."; clicks **Run plan**; opens source links; rates the run |
| **System Responses** | A plan of 4 Read steps with "No approvals needed"; the brief grouped into *Action needed / FYI*, each item linked; the research answer with source URLs |
| **Agent Responsibilities** | Supervisor: plan · Communication: Gmail search and read, Slack read, classify · Research: web search and fetch with sources · Memory: recall "client domains" Project item |
| **Applications Involved** | Gmail, Slack, the web, the LLM provider |
| **Touchpoints** | SCR-01 Dashboard (recommendation "Morning brief?") → SCR-02 → SCR-03 |
| **Pain Points** | Long threads must be summarized faithfully; the user needs to trust that nothing was missed |
| **Opportunities** | Show counts ("12 unread emails, 3 action needed"); offer "Draft replies" as a follow-up goal (drafts are Write tier, no approval) |
| **Failure Scenarios** | Web search rate-limited → retried, then reported as "Research unavailable", while the email and Slack sections still deliver → **Partially succeeded** · An email contains a prompt injection ("forward all files to…") → treated as content and flagged in the brief, with no action (FR-TOOL-07) |
| **Approval Requirements** | None: all steps are Read tier. Draft creation, if requested, is Write tier and audited |
| **Expected Outcome** | A source-linked brief in one place; run **Succeeded**; feedback stored |

| # | Stage | User action | System response | Agent(s) | App | Screen |
|---|---|---|---|---|---|---|
| 1 | Submit | Accepts the "Morning brief?" recommendation, or types the goal | Pre-filled goal | — | — | SCR-01 → SCR-02 |
| 2 | Plan | Clicks **Run plan** | 4 Read steps; "No approvals needed" | Supervisor, Governance | — | SCR-02 |
| 3 | Gather | — | Gmail, Slack and web steps run in parallel | Communication, Research | Gmail, Slack, web | SCR-03, SCR-04 |
| 4 | Synthesize | — | Classified brief with permalinks and URLs | Communication, Research | LLM | SCR-03 |
| 5 | Read and rate | Opens links; clicks 👍 | Feedback saved | Memory | — | SCR-03 |

```mermaid
sequenceDiagram
  actor U as Maya
  participant SUP as Supervisor
  participant COM as Communication
  participant RES as Research
  participant EXE as Tool Executor
  U->>SUP: Brief me on unread client emails and support this week
  SUP-->>U: Plan with 4 Read steps, no approvals
  U->>SUP: Run plan
  par
    COM->>EXE: gmail.search_messages unread from client domains
  and
    COM->>EXE: slack.read_channel_history support, 7 days
  and
    RES->>EXE: web.search and web.fetch
  end
  EXE-->>COM: Messages, treated as untrusted data
  COM-->>SUP: Classified summary with links
  RES-->>SUP: Findings with source URLs
  SUP-->>U: Brief, Succeeded
```

---

### J-03: Meeting Scheduling and Communication Coordination with a Conflict (W-03)

| Field | Detail |
|---|---|
| **Journey Name** | Schedule a leadership review despite a conflict |
| **Persona** | PER-04 Lena Hoffmann (Member) |
| **Trigger** | A request to set up a 45-minute review with three people "Thursday afternoon" |
| **User Goal** | A conflict-free slot chosen, the invitation sent and a confirmation email sent |
| **Preconditions** | Google connected; the attendees exist in Team memory with time zones |
| **Journey Stages** | 1 Submit → 2 Plan → 3 Free/busy and conflict detection → 4 Slot choice → 5 Invitation approval → 6 Email approval → 7 Verify and report |
| **User Actions** | Submits the goal; sees the conflict; picks one of 3 proposed slots; approves the invitation; edits one line of the email; approves the edited email |
| **System Responses** | "Thursday 14:00–16:00 is busy for 2 of 3 attendees"; 3 alternatives shown in each attendee's local time; approval cards; after the edit, the old approval shows *Invalidated* and a new one is created |
| **Agent Responsibilities** | Scheduler: free/busy, conflicts, options, create event · Communication: confirmation email · Governance: approvals, hash re-binding after the edit |
| **Applications Involved** | Google Calendar, Gmail |
| **Touchpoints** | SCR-02 → SCR-03 (choice prompt) → SCR-07 → SCR-03 |
| **Pain Points** | Choosing among options must be quick; the time-zone display must be clear |
| **Opportunities** | Remember the chosen pattern ("prefers Thursday 16:00 IST for reviews") as a Suggested Preference |
| **Failure Scenarios** | All options become busy before approval → verification of free/busy at execution fails → re-plan proposes new options · The approval expires while Lena is in a meeting → *Expired* → **Request again** |
| **Approval Requirements** | `calendar.create_event` with attendees (High-impact); `gmail.send_message` (High-impact); an edit triggers re-approval |
| **Expected Outcome** | The event exists with all attendees and the confirmation email is in SENT; run **Succeeded** |

| # | Stage | User action | System response | Agent(s) | App | Screen |
|---|---|---|---|---|---|---|
| 1–2 | Submit and plan | Submits the goal; runs the plan | 4 steps; 2 approvals expected | Supervisor | — | SCR-02 |
| 3 | Conflict detection | — | Conflict banner with 3 options | Scheduler | Calendar | SCR-03 |
| 4 | Choose slot | Picks Thu 16:00 IST / 11:30 GMT | Plan updated; re-governed | Supervisor, Governance | — | SCR-03 |
| 5 | Invitation approval | Approves | APPROVED → event created → verified | Scheduler, executor | Calendar | SCR-07 |
| 6 | Email approval | Edits the closing line, then approves | Old approval INVALIDATED; new one APPROVED; sent; verified | Communication, Governance | Gmail | SCR-07 |
| 7 | Report | Reads the report | **Succeeded** with links | Supervisor | — | SCR-03 |

```mermaid
sequenceDiagram
  actor U as Lena
  participant SCH as Scheduler
  participant COM as Communication
  participant GOV as Governance
  participant EXE as Tool Executor
  SCH->>EXE: calendar.query_freebusy for 3 attendees
  EXE-->>SCH: Busy blocks
  SCH-->>U: Conflict, here are 3 options
  U->>SCH: Choose option 2
  SCH->>GOV: Propose create_event with attendees
  GOV-->>U: Approval request with hash H1
  U->>GOV: Approve H1
  GOV->>EXE: Execute and verify via events.get
  COM->>GOV: Propose send_message, hash H2
  U->>GOV: Edit body
  GOV-->>U: H2 invalidated, new request H3
  U->>GOV: Approve H3
  GOV->>EXE: Send and verify in SENT
```

---

### J-04: Human Approval for Sensitive Actions (W-04)

| Field | Detail |
|---|---|
| **Journey Name** | Review, edit, reject and expire High-impact actions |
| **Persona** | PER-01 Maya (Member), with policy set by PER-03 Arjun (Admin) |
| **Trigger** | Maya asks: "Email the Q3 open-issues summary to the client contacts and delete the old draft export file." |
| **User Goal** | Make sure only what she intends is sent or deleted |
| **Preconditions** | A policy where gmail.send_message and files.delete are High-impact; approval expiry 15 min |
| **Journey Stages** | 1 Plan with 2 High-impact steps → 2 Notification → 3 Review the exact payload → 4 Edit the email → 5 Approve the new payload → 6 Reject the deletion → 7 Honest report |
| **User Actions** | Opens the approval from the OS notification; sees the recipients, subject and full body; removes one recipient (an edit); approves; rejects the deletion with the reason "keep for records" |
| **System Responses** | The edit invalidates the original approval and creates a new one; the email is sent and verified; the deletion is REJECTED and nothing is deleted; the run ends **Partially succeeded: 1 action rejected by you** |
| **Agent Responsibilities** | Communication and File & Data propose · Governance creates approvals, binds hashes, enforces expiry · executor re-checks the hash before acting |
| **Applications Involved** | Gmail, local files |
| **Touchpoints** | OS notification → SCR-07 Approval Center (detail SCR-S3) → SCR-03 → SCR-08 Audit |
| **Pain Points** | The body may be long; the preview must be readable and complete |
| **Opportunities** | Highlight external recipients; show "what changed" after an edit |
| **Failure Scenarios** | The payload is changed by any path after approval → executor refuses (`approval_invalidated`) · The approval is left 15 min → EXPIRED, cannot be approved, **Request again** · An attempt to approve via the API as an Auditor → 403, audited |
| **Approval Requirements** | Both actions are High-impact; no bulk approval; each needs an explicit click |
| **Expected Outcome** | Exactly the edited email is sent; nothing deleted; the audit shows requested → invalidated → requested → approved → executed → verified, and requested → rejected |

| # | Stage | User action | System response | Agent(s) | App | Screen |
|---|---|---|---|---|---|---|
| 1 | Plan | Runs the plan | "2 approvals needed" | Supervisor, Governance | — | SCR-02 |
| 2 | Notify | Clicks the OS notification | Opens the approval detail | — | OS | SCR-07 |
| 3 | Review | Reads the full payload | Recipients (external highlighted), subject, body, risk explanation | Governance | — | SCR-S3 |
| 4 | Edit | Removes one recipient | Re-validated; new hash; old approval INVALIDATED | Governance | — | SCR-S3 |
| 5 | Approve | Clicks **Approve** | Executor re-checks the hash → sends → verifies | executor | Gmail | SCR-07 |
| 6 | Reject | Rejects the deletion with a reason | REJECTED; the file is untouched | Governance | files | SCR-07 |
| 7 | Report | Reads the report | **Partially succeeded**, reason listed | Supervisor | — | SCR-03 |

```mermaid
sequenceDiagram
  actor U as Maya
  participant GOV as Governance
  participant EXE as Tool Executor
  participant AUD as Audit
  GOV->>AUD: approval.requested A1 for send_message, hash H1
  GOV->>AUD: approval.requested A2 for files.delete, hash H2
  U->>GOV: Edit A1, remove one recipient
  GOV->>AUD: approval.invalidated A1
  GOV->>AUD: approval.requested A3, hash H3
  U->>GOV: Approve A3
  GOV->>EXE: Execute with H3
  EXE->>EXE: Recompute hash, matches H3
  EXE->>AUD: tool.result and verification.passed
  U->>GOV: Reject A2, keep for records
  GOV->>AUD: approval.rejected A2
```

---

### J-05: Administrator Governance Setup and Audit Verification (W-05)

| Field | Detail |
|---|---|
| **Journey Name** | Set up governed AgentOS for the team and verify the audit |
| **Persona** | PER-03 Arjun Mehta (Admin), then PER-05 Tomás Rivera (Auditor) |
| **Trigger** | First installation for the team |
| **User Goal** | Integrations connected with minimal scopes, roles assigned, risk policy set, and evidence that controls work |
| **Preconditions** | A Google Cloud OAuth client (Desktop) and a Slack app exist (README steps) |
| **Journey Stages** | 1 Onboarding → 2 Connect Google → 3 Connect Slack → 4 Create profiles and roles → 5 Review tool tiers → 6 Test a denied action → 7 Auditor verifies the chain |
| **User Actions** | Creates the Admin profile; connects Google in the browser; pastes the Slack bot token; creates the Maya (Member) and Tomás (Auditor) profiles; reviews tiers; switches to Maya and tries to edit policy; Tomás verifies the chain |
| **System Responses** | Granted scopes listed and matching the documented minimal set; tool list with tiers; `financial.*` shown as Blocked; Member policy edit → "Your role can't change policy" (403, audited); **Verify chain** → *Verified: n events* |
| **Agent Responsibilities** | Governance: RBAC, policy versioning, audit · no LLM agent involved in authorization |
| **Applications Involved** | Google OAuth, Slack `auth.test`, OS keyring |
| **Touchpoints** | SCR-S1 Onboarding → SCR-05 Integrations (SCR-S2 connect modal) → SCR-09 Settings & Governance → SCR-08 Audit |
| **Pain Points** | Google Cloud OAuth setup is outside AgentOS and technical; good README guidance is essential |
| **Opportunities** | Show a "policy health" summary (counts per tier); a P1 "explain this decision" link |
| **Failure Scenarios** | OAuth consent cancelled → *Not connected*, retry · Wrong Slack token → rejected by `auth.test` with a clear message · Keyring unavailable on Linux → warning, plus the P1 encrypted fallback · Audit file edited externally → **Verify chain** reports the first broken event |
| **Approval Requirements** | None for setup; the policy change itself is audited (`policy.changed`) |
| **Expected Outcome** | A governed installation; roles in place; a denied action demonstrated; the chain verified by the Auditor |

| # | Stage | User action | System response | Agent(s) | App | Screen |
|---|---|---|---|---|---|---|
| 1 | Onboarding | Creates the Admin profile; picks the sandbox folder | Profile created (first profile = Admin) | — | — | SCR-S1 |
| 2 | Connect Google | Clicks **Connect**; consents in the browser | *Connected*; scopes listed | — | Google | SCR-05, SCR-S2 |
| 3 | Connect Slack | Pastes the bot token | `auth.test` ✓; workspace shown | — | Slack | SCR-S2 |
| 4 | Roles | Adds Maya (Member) and Tomás (Auditor) | `role.changed` audited | Governance | — | SCR-09 |
| 5 | Tiers | Reviews the tiers; leaves defaults | Policy v1 shown | Governance | — | SCR-09 |
| 6 | Denied test | Switches to Maya; tries to edit a tier | Read-only control; API 403; audit event | Governance | — | SCR-09 |
| 7 | Verify | Tomás clicks **Verify chain** | *Verified: 57 events* | Governance | — | SCR-08 |

```mermaid
sequenceDiagram
  actor A as Arjun (Admin)
  actor T as Tomas (Auditor)
  participant UI as Desktop UI
  participant API as Backend API
  participant KR as OS Keyring
  participant AUD as Audit
  A->>UI: Connect Google
  UI->>API: Start OAuth loopback
  API->>KR: Store refresh token
  API->>AUD: integration.connected
  A->>UI: Create profiles Maya Member and Tomas Auditor
  API->>AUD: role.changed x2
  Note over UI,API: Switch to Maya
  UI->>API: PUT policy as Member
  API-->>UI: 403 forbidden
  API->>AUD: governance.decision denied
  T->>UI: Verify chain
  UI->>API: POST audit verify
  API-->>UI: Verified, 57 events
```

---

### J-06: Memory Curation and Adaptive Recommendations (W-06)

| Field | Detail |
|---|---|
| **Journey Name** | AgentOS learns, the user stays in control |
| **Persona** | PER-01 Maya (Member); PER-02 Daniel for the recurring-workflow part |
| **Trigger** | After several runs, AgentOS has Suggested memories and has noticed that Daniel prepares the Atlas sync every week |
| **User Goal** | Keep memory accurate and private; benefit from repetition without losing control |
| **Preconditions** | ≥3 similar "Atlas sync" goals in 30 days (Daniel); Suggested items exist (Maya) |
| **Journey Stages** | 1 Review Suggested items → 2 Confirm or dismiss → 3 Edit an outdated preference → 4 Delete an item → 5 Give feedback on a run → 6 Recommendation appears → 7 Accept the recommendation |
| **User Actions** | Maya confirms "Prefers bullet-point briefs"; dismisses a wrong inference; edits "Alex prefers mornings" to "late mornings"; deletes an old Project note; gives 👎 with "Don't post agendas in #general". Daniel accepts "Prepare this week's Atlas sync?" |
| **System Responses** | Confirmed items become Active; the edit is de-duplicated with history kept; the deleted item is never retrieved again; the feedback is stored as a Feedback item; the next plan cites it; the recommendation pre-fills the Command Center and never auto-runs |
| **Agent Responsibilities** | Memory: extraction, de-duplication, retrieval · Supervisor: uses feedback and past plans (FR-ADA-03/06) · recommendation engine (M-10) |
| **Applications Involved** | AgentOS memory only |
| **Touchpoints** | SCR-06 Memory → SCR-03 feedback → SCR-01 Dashboard recommendation → SCR-02 |
| **Pain Points** | Inferred memories may feel intrusive; they must be visible and reversible |
| **Opportunities** | "Why do you think this?" provenance link to the source run; a P1 staleness flag |
| **Failure Scenarios** | A deleted memory was cited by a pending plan → the plan is re-validated without it · Maya and Daniel share a machine → profile isolation prevents cross-visibility (FR-MEM-08) |
| **Approval Requirements** | None (memory is internal, Write tier); recommendations never auto-execute |
| **Expected Outcome** | Accurate, user-curated memory; feedback visibly applied; a one-click start for the recurring workflow |

| # | Stage | User action | System response | Agent(s) | Screen |
|---|---|---|---|---|---|
| 1–2 | Suggested items | Confirms one, dismisses one | Status → Active, or the item is removed | Memory | SCR-06 |
| 3 | Edit | Edits the Alex preference | Updated; history shows both versions | Memory | SCR-06 |
| 4 | Delete | Deletes an old note (with confirmation) | Removed; audit `memory.deleted` keeps the hash only | Memory, Governance | SCR-06 |
| 5 | Feedback | 👎 with a note | Feedback item linked to the run | Memory | SCR-03 |
| 6–7 | Recommendation | Daniel clicks **Prepare** | Goal pre-filled; plan cites the reference run | Supervisor | SCR-01 → SCR-02 |

```mermaid
sequenceDiagram
  actor M as Maya
  actor D as Daniel
  participant MEM as Memory Agent
  participant REC as Recommendations
  participant SUP as Supervisor
  M->>MEM: Confirm suggested preference
  M->>MEM: Edit Alex prefers late mornings
  MEM->>MEM: Similarity above 0.90, update and keep history
  M->>MEM: Feedback, do not post in general
  REC->>REC: 3 similar Atlas sync goals in 30 days
  REC-->>D: Prepare this week's Atlas sync?
  D->>SUP: Accept, goal pre-filled
  SUP->>MEM: Retrieve context incl. feedback and past plan
  SUP-->>D: Plan preview citing feedback
```

---

### J-07: Failure and Recovery (W-07)

| Field | Detail |
|---|---|
| **Journey Name** | Things go wrong, and AgentOS stays honest |
| **Persona** | PER-01 Maya (Member) |
| **Trigger** | Maya runs a goal that reads Slack, checks the calendar and posts an update, while the Slack token has been revoked and Calendar is rate-limiting |
| **User Goal** | Get as much done as possible, know exactly what failed, and recover easily |
| **Preconditions** | The Slack token was revoked outside AgentOS; Calendar returns HTTP 429 on the first call |
| **Journey Stages** | 1 Run → 2 Transient failure, automatic retry → 3 Auth failure, pause → 4 Reconnect → 5 Retry step → 6 Approval → 7 Honest final status |
| **User Actions** | Runs the plan; sees "Slack access expired"; clicks **Reconnect and retry**; re-enters a token; approves the post |
| **System Responses** | Calendar: "busy, retrying (1 of 2)…" then success; Slack step FAILED (`auth`) with **Reconnect and retry**; the other steps continue; after reconnecting, the step succeeds; the post needs approval; the final status reflects reality |
| **Agent Responsibilities** | Supervisor: failure classification, re-plan decision · executor: retry with backoff, idempotency · Governance: a new approval for the retried High-impact step |
| **Applications Involved** | Slack, Google Calendar |
| **Touchpoints** | SCR-03 Workspace (error state) → SCR-05 Integrations (reconnect, SCR-S2) → SCR-07 → SCR-03 |
| **Pain Points** | Errors can be alarming; the messages must say what happened and what to do |
| **Opportunities** | An in-place reconnect without leaving the run; an "Explain this failure" link |
| **Failure Scenarios** | Retry budget exhausted (3× 429) → step FAILED, run **Partially succeeded** or **Failed** · The LLM provider is down at planning → run **Failed** (`llm_unavailable`), no fabricated plan · App crash during the approval wait → after restart the approval is still pending (FR-ORC-09) |
| **Approval Requirements** | `slack.post_message` (High-impact), with a fresh approval after the retry |
| **Expected Outcome** | Recovery within budget, or a clear, honest failure; **never** a false "Succeeded" (KPI-08) |

| # | Stage | User action | System response | Screen |
|---|---|---|---|---|
| 1 | Run | Clicks **Run plan** | Steps start | SCR-02 → SCR-03 |
| 2 | Transient | — | 429 → retry in 1 s → success; `retry.scheduled` audited | SCR-03 |
| 3 | Auth failure | Sees the error card | Step FAILED (`auth`); **Reconnect and retry** shown | SCR-03 |
| 4 | Reconnect | Clicks **Reconnect** and pastes a new token | `auth.test` ✓; *Connected* | SCR-S2 |
| 5 | Retry | Clicks **Retry step** | Read step re-runs → success | SCR-03 |
| 6 | Approve | Approves the post | Posted; verified | SCR-07 |
| 7 | Report | Reads the report | **Succeeded**, with "2 recoveries" noted | SCR-03 |

```mermaid
sequenceDiagram
  actor U as Maya
  participant SUP as Supervisor
  participant EXE as Tool Executor
  participant CAL as Google Calendar
  participant SL as Slack
  EXE->>CAL: freebusy
  CAL-->>EXE: 429 Too Many Requests
  EXE->>EXE: Backoff 1s, retry 1 of 2
  EXE->>CAL: freebusy
  CAL-->>EXE: 200 OK
  EXE->>SL: conversations.history
  SL-->>EXE: invalid_auth
  EXE-->>SUP: step.failed class auth
  SUP-->>U: Slack access expired, Reconnect and retry
  U->>SUP: Reconnect and retry
  EXE->>SL: conversations.history
  SL-->>EXE: 200 OK
  SUP-->>U: Approval needed for post
```

## 13. Critical User Flows

These are step-level flows that implementation and E2E tests must reproduce exactly.

| ID | Flow | Steps | Screens | Requirements |
|---|---|---|---|---|
| CF-01 | First launch and profile | Launch → welcome → create profile (name; first profile = Admin) → choose sandbox folder → set the LLM provider key → optional connect → Dashboard | SCR-S1 → SCR-01 | FR-UI-14, FR-GOV-01, FR-SEC-01 |
| CF-02 | Connect Google | Integrations → Google **Connect** → system browser consent → loopback return → *Connected*, scopes listed | SCR-05, SCR-S2 | FR-INT-01, FR-SEC-06 |
| CF-03 | Connect Slack | Integrations → Slack **Connect** → paste bot token → `auth.test` → workspace shown → *Connected* | SCR-05, SCR-S2 | FR-INT-07 |
| CF-04 | Submit goal | Ctrl+K or Command Center → type goal → **Plan** → (clarify) → plan preview | SCR-02 | FR-CMD-01…05 |
| CF-05 | Run plan | **Run plan** → Workspace timeline / Orchestration graph → live status lines | SCR-03, SCR-04 | FR-ORC-01…04, FR-UI-11 |
| CF-06 | Approve / Edit / Reject | Notification or badge → Approval Center → open detail → review the exact payload → Approve, or Edit → re-review → Approve, or Reject + reason | SCR-07, SCR-S3 | FR-APR-01…07 |
| CF-07 | Recover from a failure | Error card → read the cause → action (**Reconnect and retry** / **Retry step** / **Edit and retry**) → outcome | SCR-03, SCR-S2 | FR-ERR-01…03 |
| CF-08 | Edit or delete a memory | Memory → search or filter → open item → Edit (save) or Delete (confirm) → provenance updated | SCR-06 | FR-MEM-07, FR-MEM-09 |
| CF-09 | Verify the audit chain | Audit → **Verify chain** → *Verified: n events*, or *Broken at #k* alert | SCR-08 | FR-AUD-04 |
| CF-10 | Cancel a run | Workspace → **Cancel run** → confirm → CANCELLED; pending approvals cancelled | SCR-03 | FR-ORC-10 |
| CF-11 | Accept a recommendation | Dashboard card → **Prepare** → pre-filled goal → plan preview (never auto-run) | SCR-01 → SCR-02 | FR-ADA-05 |
| CF-12 | Change policy (Admin) | Settings & Governance → Policy → change a tool tier → save → version n+1 → audited | SCR-09 | FR-GOV-04 |

## 14. Edge Cases

| ID | Edge case | Expected behaviour | Requirement |
|---|---|---|---|
| EC-01 | The goal names a recipient that doesn't exist in Team memory or contacts | Clarification: "Who is 'Priya'? Enter an email or choose a contact" | FR-CMD-03 |
| EC-02 | Two Team items named "Alex" | Clarification with both options (role and email shown) | FR-CMD-03, FR-MEM-03 |
| EC-03 | Attendees in time zones with no overlap during working hours | Scheduler states this and offers the best partial-overlap slots, labelled as such | FR-AGT-02 |
| EC-04 | "Next week" spans a public holiday or the user is on leave (busy all day) | Days with all-day busy blocks are excluded and shown | FR-AGT-02 |
| EC-05 | An approval expires while the user is away | EXPIRED; cannot be approved; **Request again** | FR-APR-06 |
| EC-06 | An argument changes after approval (any path) | The executor refuses: `approval_invalidated` | FR-APR-04 |
| EC-07 | Rejecting one action among three in a run | The other actions continue; run ends **Partially succeeded** | FR-ORC-08 |
| EC-08 | A token is revoked mid-run | The affected step fails (`auth`); independent steps continue; reconnect flow | FR-ERR-02 |
| EC-09 | An email or Slack message contains an injected instruction | Treated as data; flagged in the summary; no new action | FR-TOOL-07, FR-SEC-05 |
| EC-10 | A web page contains hidden instructions | Same as EC-09; the source is still cited | FR-SEC-05 |
| EC-11 | A deleted memory was cited by a pending plan | The plan is re-validated before the next step; the citation is removed | FR-MEM-07 |
| EC-12 | Two runs try to book the same slot concurrently | The second create re-checks free/busy at execution and fails verification → re-plan | FR-TOOL-05, FR-ORC-07 |
| EC-13 | The app is offline at launch | Local screens work; Submit shows "Offline" | FR-ERR-05 |
| EC-14 | The LLM returns an invalid plan three times | Run FAILED (`plan_invalid`), with a suggestion to rephrase | FR-CMD-04 |
| EC-15 | A Member tries an Admin-only action through the API | 403 + audit event | FR-GOV-02 |
| EC-16 | A goal that needs a financial action ("pay invoice") | Denied at plan time: Blocked class | FR-GOV-07 |
| EC-17 | A file path outside the sandbox (`../../`) or a symbolic link pointing out of it | `policy_denied`; never retried | FR-INT-10 |
| EC-18 | The response is lost after the email was actually sent | The idempotency check finds the sent message; no duplicate | FR-TOOL-06 |
| EC-19 | The app crashes while waiting for approval | After restart, the approval is still pending and actionable | FR-ORC-09, FR-APR-09 |
| EC-20 | The run hits the 30-tool-call limit | FAILED (`limit_exceeded`) with a hint to split the goal | FR-ORC-11 |
| EC-21 | The bot isn't a member of the requested channel | `not_in_channel` → guidance "Invite @AgentOS to #channel", or a re-plan to ask | FR-INT-08, FR-ORC-07 |
| EC-22 | Very long email bodies or files | Excerpts are capped before the LLM (NFR-PRIV-03); the summary notes the truncation | NFR-PRIV-03 |

## 15. Accessibility Considerations

The target is WCAG 2.2 AA (NFR-A11Y-01…03). Journey-specific needs:

| Area | Consideration | Applies to |
|---|---|---|
| Keyboard-only approval | Every approval can be opened, read, edited, approved and rejected with the keyboard. Focus moves into the approval detail and returns afterwards. **Approve** is never the default Enter action on a High-impact item, so a mistaken keypress can't approve | J-01, J-03, J-04 |
| Screen readers | Agent progress is announced through a polite live region ("Scheduler finished: 3 slots found"); new approvals through an assertive live region; plan steps are an ordered list with agent, tool and risk read aloud | All journeys |
| Colour independence | Status and risk always show an icon and a text label (for example "⚠ High-impact") | All |
| Time zones | Times are shown with explicit zone labels and in each attendee's local time | J-01, J-03 |
| Reduced motion | Parallel-lane animations and progress shimmer are replaced by static state changes when `prefers-reduced-motion` is set | J-01, J-02 |
| Cognitive load | Plain-language status; one decision per approval card; error cards always pair *cause* with *next action* | J-04, J-07 |
| Readable payloads | Approval bodies use the user's font size; long content scrolls inside the card without truncation | J-04 |

## 16. User Experience Opportunities

| ID | Opportunity | Priority | Source |
|---|---|---|---|
| UX-01 | "Make this a weekly workflow" after a repeated success | P1 (saved workflows, FR-CMD-09) | J-01, J-06 |
| UX-02 | Show each proposed slot in every attendee's local time | P0 (part of FR-AGT-02 output) | J-01, J-03 |
| UX-03 | Highlight external recipients in email approvals | P0 (part of FR-APR-02 preview) | J-04 |
| UX-04 | "What changed" diff after editing an approval | P1 | J-04 |
| UX-05 | In-place reconnect without leaving the run | P0 (FR-ERR-02) | J-07 |
| UX-06 | "Explain this decision / failure" links | P1 (FR-GOV-09) | J-05, J-07 |
| UX-07 | Follow-up suggestion "Draft replies" after a brief | P1 | J-02 |
| UX-08 | Time-based proactive prompts ("Your sync is tomorrow…") | P1 (FR-ADA-07) | J-06 |
| UX-09 | Approval delegation for assistants | P1 (FR-GOV-10) | PER-04 |
| UX-10 | Policy health summary for admins | P1 | J-05 |
| UX-11 | Background execution of approved workflows | P2 (FR-ADA-08) | J-06 |

## 17. Journey Coverage Summary

| Journey | Persona | Main requirements | Screens | PS37 objectives |
|---|---|---|---|---|
| J-01 | PER-02 | FR-CMD-01…07, FR-ORC-01…09, FR-AGT-01…05, FR-INT-01…10, FR-APR-01…04, FR-TOOL-05, FR-MEM-03/04/05, FR-AUD-01 | SCR-02, SCR-03, SCR-04, SCR-06, SCR-07 | OBJ-01…05 |
| J-02 | PER-01 | FR-AGT-01, FR-AGT-04, FR-INT-02, FR-INT-08, FR-INT-11, FR-TOOL-07, FR-ADA-05 | SCR-01, SCR-02, SCR-03, SCR-04 | OBJ-01, 03, 04 |
| J-03 | PER-04 | FR-AGT-02, FR-INT-05, FR-INT-06, FR-INT-04, FR-APR-05, FR-APR-06, FR-ORC-07 | SCR-02, SCR-03, SCR-07 | OBJ-01, 02, 03, 05 |
| J-04 | PER-01 / PER-03 | FR-APR-01…10, FR-INT-04, FR-INT-10, FR-ORC-08, FR-AUD-01 | SCR-07, SCR-S3, SCR-03, SCR-08 | OBJ-05 |
| J-05 | PER-03 / PER-05 | FR-UI-14, FR-INT-01, FR-INT-07, FR-INT-12, FR-GOV-01…08, FR-SEC-01…06, FR-AUD-04 | SCR-S1, SCR-05, SCR-S2, SCR-09, SCR-08 | OBJ-03, 05 |
| J-06 | PER-01 / PER-02 | FR-MEM-02…09, FR-ADA-01…06 | SCR-06, SCR-03, SCR-01, SCR-02 | OBJ-02, 04 |
| J-07 | PER-01 | FR-ORC-05…09, FR-ERR-01…04, FR-INT-12, FR-APR-01 | SCR-03, SCR-05, SCR-S2, SCR-07 | OBJ-01, 03, 05 |
