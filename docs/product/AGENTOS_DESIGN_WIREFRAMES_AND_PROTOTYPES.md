# AgentOS: Designs, Wireframes and Prototypes

| Field | Value |
|---|---|
| Document | `docs/product/AGENTOS_DESIGN_WIREFRAMES_AND_PROTOTYPES.md` (DOC_03) |
| Version | 1.0 · 2026-11-30 · Approved baseline |
| Related | `AGENTOS_PRD.md` (FR-UI-*, NFR-A11Y-*), `AGENTOS_USER_PERSONAS_AND_JOURNEYS.md` (J-01…J-07, CF-01…CF-12), `AGENTOS_REQUIREMENTS_TRACEABILITY.md` |
| Prototype | `docs/product/prototype/index.html`: a clickable HTML prototype with **sample data only** (see §15) |
| Implementation status | **No application UI exists.** The wireframes and the prototype are design artifacts. The prototype simulates agent activity with scripted sample data and carries a permanent banner saying so. It is not product functionality and must never be presented as such |

## 1. Design Overview

AgentOS's interface has one job: let a person hand a goal to a team of agents and **stay in control**. They should see the plan before it runs, understand what each agent is doing, decide on every consequential action, and trust the final result because it has been verified. The visual language is a calm "control room":
- a persistent navigation rail;
- a working canvas;
- a right-hand **inspector** that shows the step or approval in focus.

The design covers the nine mandatory screens (SCR-01…09) and four supporting views (SCR-S1…S4) for the MVP flows in the journeys document.

## 2. Design Goals

| ID | Goal | Measure (design review) | Requirement |
|---|---|---|---|
| DG-1 | Make autonomous execution legible: a non-technical user can say what each agent is doing right now | Every running step shows a plain-language status line | FR-AGT-08, NFR-USA-02 |
| DG-2 | Keep the user in control: nothing consequential happens without an explicit decision | High-impact actions appear only as pending decisions with the exact payload; no screen shows them pre-approved | FR-APR-01…07 |
| DG-3 | Make the outcome honest: success, partial success and failure are visually distinct and never blurred | Five distinct terminal run states with icon + label | FR-ORC-08 |
| DG-4 | Keep one place to start: any task begins from the Command Center or Ctrl+K | Shortcut available on every screen | FR-UI-12 |
| DG-5 | Make governance inspectable: risk, policy and audit are visible, not hidden in logs | Risk badge on every step; a chain status indicator on Audit | FR-GOV-03, FR-AUD-04 |
| DG-6 | Be accessible: WCAG 2.2 AA | §18 checklist passes | NFR-A11Y-01…03 |

## 3. Design Principles

1. **Plan before motion.** Show the plan, the context used and the approvals expected *before* anything runs.
2. **One decision per card.** An approval card asks for exactly one decision, about one action, with everything needed to make it.
3. **State is shape + word + colour.** Every status uses an icon, a text label and a colour, in that order of importance.
4. **Narrate, don't log.** The primary text describes the action in human terms. Technical details (tool name, hash, IDs) sit one level down, in the inspector.
5. **Calm by default, loud when it matters.** Neutral surfaces dominate. Colour is reserved for state and risk, and motion only for live activity.
6. **Same object, same place.** A step looks the same in the plan preview, the timeline, the graph and the audit log (§11 *StepCard*).
7. **Never decorate with false activity.** Animation reflects real state changes. In the prototype they are scripted and labelled as such.

## 4. Platform and Screen Constraints

| Constraint | Value |
|---|---|
| Platform | Electron desktop (Windows 11 primary; Ubuntu 22.04/24.04), which renders a Chromium web UI |
| Window | Minimum **1024 × 700**; reference layout **1440 × 900**; resizable |
| Input | Mouse/trackpad and full keyboard; no touch-specific design in the MVP |
| Density | Desktop density: body text 14 px, controls 32 px high (36 px for primary actions) |
| Offline | Local screens (Memory, history, Audit, Settings) work offline; network-dependent actions show offline state (FR-ERR-05) |
| Fonts | Bundled locally under the SIL OFL licence: Inter (UI), Space Grotesk (display: screen titles and key numerals only), JetBrains Mono (IDs, hashes, timestamps). No font CDN in the app. The prototype falls back to system UI fonts when these are not installed |
| Security | No remote content in the renderer; strict CSP (FR-SEC-02). All icons are inline SVG |
| OS integration | Native notifications for approvals and run completion (FR-NOT-02); deep links into the Approval Center |

## 5. Information Architecture

```mermaid
flowchart TB
  APP[AgentOS] --> DASH[SCR-01 Dashboard]
  APP --> CMD[SCR-02 Command Center]
  APP --> RUNS[Runs]
  RUNS --> WS[SCR-03 Task Execution Workspace]
  RUNS --> ORC[SCR-04 Agent Activity and Orchestration View]
  WS --> DRW[SCR-S4 Step detail drawer]
  APP --> APR[SCR-07 Approval Center]
  APR --> APD[SCR-S3 Approval detail and edit]
  APP --> MEM[SCR-06 Semantic Memory]
  APP --> INT[SCR-05 Integrations Hub]
  INT --> CON[SCR-S2 Connect integration]
  APP --> AUD[SCR-08 Audit and Activity Logs]
  APP --> SET[SCR-09 Settings and Governance]
  APP -.first launch.-> ONB[SCR-S1 Onboarding]
```

**Content model per area:**

| Area | Primary objects | Secondary objects |
|---|---|---|
| Dashboard | Runs, Approval requests, Recommendations | Integration health, recent Audit events |
| Command | Goal, GoalInterpretation, Plan | Memory items used, expected approvals |
| Runs | Run, Steps, Final report | Tool calls, verifications, feedback |
| Approvals | Approval requests | Payload, risk explanation, decision history |
| Memory | Memory items (5 types) | Provenance, usage, history |
| Integrations | Integrations, Tools | Scopes, status, risk tiers |
| Audit | Audit events, Decision trees | Chain status |
| Settings | Profiles, Roles, Policy | Preferences, LLM provider, security status |

## 6. Navigation Structure

**Navigation rail** (left, 232 px expanded, 64 px collapsed), top to bottom:

| Order | Item | Notes |
|---|---|---|
| 1 | Dashboard | — |
| 2 | Command Center | — |
| 3 | Runs | Opens the most recent run; a run list is in the header switcher |
| 4 | Approvals | **Count badge**; amber when > 0 |
| 5 | Memory | — |
| 6 | Integrations | Warning dot when any integration is in Expired or Error state |
| 7 | Audit | — |
| 8 | Settings & Governance | — |
| Footer | Active profile + role chip | Opens the profile switcher (FR-UI-13) |

**Top bar:** the global command bar (Ctrl/Cmd+K), connection and offline indicator, notifications bell, and in the prototype only, a *Prototype controls* toggle.

**Keyboard map:**

| Keys | Action |
|---|---|
| Ctrl+K | Command bar |
| Ctrl+Enter | Plan / Run plan in the Command Center |
| G then D / C / R / A / M / I / L / S | Go to Dashboard / Command / Runs / Approvals / Memory / Integrations / Audit / Settings |
| Esc | Close drawer or modal |
| J / K | Next / previous item in lists |

**Deep links:**

| From | Opens |
|---|---|
| OS notification | Approval detail (SCR-S3) |
| Dashboard cards | The run (SCR-03) or the approval |
| Audit event | Its step in the run |

## 7. Application Layout

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ Top bar 56px: [≡] AgentOS   [ Ctrl+K  Describe a goal…                    ]  ● Online  🔔 │
├────────────┬─────────────────────────────────────────────────────────┬───────────────────┤
│ Nav rail   │ Canvas (fluid, max content 1120px)                      │ Inspector 380px   │
│ 232px      │ - Screen title (Space Grotesk 24/32)                     │ (contextual;      │
│            │ - Screen toolbar (filters, primary action right)         │  slides in for    │
│            │ - Content regions                                        │  step / approval  │
│            │                                                          │  / memory item)   │
│ Profile ▾  │                                                          │                   │
└────────────┴─────────────────────────────────────────────────────────┴───────────────────┘
```

**Grid.** 12 columns inside the canvas, 24 px gutters, 24 px canvas padding. Dashboard cards use 4/4/4 or 8/4 columns.

**Inspector.** A 380 px overlay drawer below 1280 px window width; docked (pushing the canvas) at ≥ 1280 px.

## 8. Design System Foundations

**Token set.** These values are normative for the implementation and are mirrored in `prototype/styles.css`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#F5F7FA` | `#0E1218` | App background (cool neutral, biased toward the accent) |
| `--surface` | `#FFFFFF` | `#151A22` | Panels, cards |
| `--surface-2` | `#EDF1F6` | `#1C2330` | Inset areas, table headers, inspector |
| `--border` | `#D7DDE6` | `#2A3341` | Dividers, outlines |
| `--fg` | `#131A24` | `#E6EAF1` | Primary text |
| `--fg-muted` | `#586274` | `#9BA6B8` | Secondary text |
| `--accent` | `#2F55D4` | `#7C9BFF` | Primary actions, focus, links, *running* state |
| `--accent-fg` | `#FFFFFF` | `#0E1218` | Text on the accent |
| `--ok` / `--ok-bg` | `#1D7A4E` / `#E2F3E9` | `#4CC38A` / `#12291E` | Succeeded, verified, connected |
| `--warn` / `--warn-bg` | `#9A5A00` / `#FFF0D9` | `#F0B44C` / `#2E2410` | Awaiting approval, retrying, expired, token expired |
| `--danger` / `--danger-bg` | `#B42318` / `#FDE8E6` | `#FF7A6E` / `#341719` | Failed, rejected, High-impact risk, broken chain |
| `--partial` / `--partial-bg` | `#6A4BB6` / `#EFEAFB` | `#B49CFF` / `#231C38` | Partially succeeded |

**Shape:**
- **Radius:** 6 px on controls, chips and inputs; 10 px on panels, cards and modals; 999 px on pills and badges.
- **Elevation:** 0 = flat with a 1 px border (default); 1 = popovers and the inspector overlay (`0 4px 16px rgb(0 0 0 / .08)`); 2 = modals (`0 12px 32px rgb(0 0 0 / .16)`). Shadows are reserved for floating layers.

**Motion:**
- **Durations:** fast 120 ms (hover, press); base 200 ms (drawer, toast); live 1.2 s loop (the running-state shimmer, only on RUNNING steps).
- **Easing:** `cubic-bezier(.2,.8,.2,1)`.
- **Reduced motion:** `prefers-reduced-motion: reduce` disables the shimmer and slide transitions.

**Iconography.** 16 px and 20 px outline icons with a 1.5 px stroke, inline SVG. Each state has a dedicated glyph (§16).

## 9. Typography and Spacing

| Role | Family | Size / line height | Weight | Use |
|---|---|---|---|---|
| Display | Space Grotesk | 28/36 | 600 | Run outcome headline, first-run welcome |
| Title | Space Grotesk | 22/30 | 600 | Screen titles |
| Heading | Inter | 16/24 | 600 | Panel and card headings |
| Body | Inter | 14/22 | 400 | Default text; maximum line length about 72 characters in reading areas |
| Small | Inter | 13/20 | 400 | Secondary text, table cells |
| Label | Inter | 12/16 | 600, +0.04em, uppercase | Eyebrows, column headers, tier labels |
| Mono | JetBrains Mono | 12/18 | 400 | Run, step and approval IDs, hashes (`sha256:9f2c…e41a`), timestamps, tool names |

**Numerals.** `font-variant-numeric: tabular-nums` applies wherever numbers align: times, counts and durations.

**Spacing scale.** 4 · 8 · 12 · 16 · 24 · 32 · 48 px, with one rule per layer:

| Layer | Spacing |
|---|---|
| Inside a control | 8 / 12 |
| Inside a card | 16 |
| Between cards | 16 / 24 |
| Between sections | 32 |
| Screen padding | 24 |

## 10. Color and Theme Strategy

- **Neutrals carry the interface; colour carries meaning.** About 90% of pixels are neutral. The accent (cobalt) marks interactivity and the *running* state. The four semantic hues encode outcomes and risk only (ok, warn, danger, partial).
- **Status and risk are separate vocabularies:**

| Vocabulary | Values |
|---|---|
| **Run and step status** | Queued/Pending (grey) · Running (accent) · Awaiting approval (warn) · Retrying (warn) · Verifying (accent) · Succeeded (ok) · Partially succeeded (partial) · Failed (danger) · Rejected (danger) · Expired (warn) · Skipped or Cancelled (grey) |
| **Risk tier** | Read (grey outline badge) · Write (accent outline badge) · **High-impact** (danger *filled* badge) · Blocked (solid dark badge with a lock icon) |

- **Themes.** Light and dark follow the OS (FR-UI-15 adds a manual override in P1). Dark values are tuned separately so that every semantic pair keeps ≥ 4.5:1 text contrast. They are not an inversion of the light values.
- **Contrast targets.** All text pairs ≥ 4.5:1. Badge and state glyphs ≥ 3:1 against their background. Focus ring: 2 px `--accent` outline with a 2 px offset.

## 11. Reusable UI Components

| Component | Anatomy | Variants and states | Used on |
|---|---|---|---|
| **GoalComposer** | Multiline input (2–8 rows), hint, character counter (2,000), **Plan** button | idle · typing · submitting · disabled (offline) · error | SCR-02, command bar |
| **InterpretationSummary** | Chips for people (with time zone), dates, channels, files; "Context used: n memories" link | normal · ambiguous (amber chip with a question) | SCR-02 |
| **ClarificationCard** | Question, options (radio) or free text, **Continue** | pending · answered | SCR-02 |
| **StepCard** | Step ID (mono) · agent chip · plain-language title · tool (mono, small) · RiskBadge · StatusPill · dependency hint · duration | All step states (§23); compact (plan preview) / full (timeline) | SCR-02, SCR-03, SCR-08 |
| **AgentChip** | Agent glyph + name | Supervisor, Communication, Scheduler, File & Data, Research, Memory, Governance | All run views |
| **RiskBadge** | Icon + tier label | Read · Write · High-impact · Blocked | Plan, steps, tools, approvals |
| **StatusPill** | Icon + label + colour | Run and step states (§10) | Everywhere |
| **ApprovalCard** | Header (action in plain words + RiskBadge) · *What will happen* payload (recipients with external ones highlighted, subject, body, time with zones, channel, path) · why this needs approval · expiry countdown · **Approve** / **Edit** / **Reject** · run and step link · hash (mono, small) | pending · editing · approved · rejected · expired · invalidated | SCR-07, SCR-S3, Dashboard |
| **TimelineEvent** | Time (mono) · actor · plain sentence · expand caret | supervisor decision · step event · approval · verification · error | SCR-03 |
| **DagNode / DagEdge** | Node: agent glyph, step ID, short title, state ring; Edge: dependency arrow | state variants; highlighted path | SCR-04 |
| **MemoryItemCard** | Type tag · content · source · used-in count · confidence · status | Active · Suggested (Confirm/Dismiss) · editing · stale (P1) | SCR-06 |
| **IntegrationCard** | Logo glyph (generic) · name · status · granted scopes · tool count · **Connect / Reconnect / Disconnect** | not connected · connecting · connected · expired · error · roadmap (disabled, "Not available in MVP") | SCR-05, SCR-01 |
| **AuditRow** | Seq · time · actor · event type · summary · hash fragment | normal · error · approval · expanded | SCR-08 |
| **ChainStatus** | Shield icon + "Verified: n events", or "Broken at #k" | unknown · verifying · verified · broken | SCR-08, SCR-09 |
| **PolicyRuleRow** | Tool · integration · tier select · approval rule · last changed | editable (Admin) · read-only | SCR-09 |
| **EmptyState / LoadingSkeleton / ErrorPanel** | Icon, one-sentence explanation, primary action | per screen (§19–21) | All |
| **Toast** | Icon, message, optional action; auto-dismiss after 5 s (approvals persist until opened) | info · success · warning · error | Global |
| **ConfirmDialog** | Title, consequence sentence, destructive button on the right | delete memory · disconnect · cancel run | Various |
| **InspectorDrawer** | Header, tabs (Details / Inputs / Output / Audit), close | step · approval · memory item | SCR-03, 04, 06, 07 |

## 12. Screen Inventory

| ID | Screen | Purpose | Primary persona | Key requirements | Journeys |
|---|---|---|---|---|---|
| SCR-01 | Dashboard | Tasks, recent activity, workflows, recommendations, integration health | PER-01, PER-02 | FR-UI-02, FR-ADA-05, FR-INT-12 | J-02, J-06 |
| SCR-02 | AgentOS Command Center | Submit natural-language goals; clarify; preview the plan | PER-01, PER-02 | FR-UI-03, FR-CMD-01…07 | J-01…J-04, J-06, J-07 |
| SCR-03 | Task Execution Workspace | Supervisor decisions, agent assignments, progress, results, final report | PER-01, PER-02 | FR-UI-04, FR-ORC-*, FR-ERR-*, FR-ADA-02 | J-01…J-04, J-06, J-07 |
| SCR-04 | Agent Activity & Orchestration View | Agent collaboration, dependencies, live status | PER-02 | FR-UI-05, FR-ORC-02, FR-ORC-03 | J-01, J-02 |
| SCR-05 | Integrations Hub | Connected apps, authentication status, permissions, tools | PER-03 | FR-UI-06, FR-INT-01, 07, 12, FR-SEC-06 | J-05, J-07 |
| SCR-06 | Semantic Memory | Preferences, project and team context, episodes, feedback | PER-01 | FR-UI-07, FR-MEM-02…09 | J-01, J-06 |
| SCR-07 | Approval Center | Review, edit, approve or reject sensitive actions | PER-01, PER-04 | FR-UI-08, FR-APR-01…10 | J-01, J-03, J-04, J-07 |
| SCR-08 | Audit & Activity Logs | Actions, timestamps, decisions, history, chain verification | PER-03, PER-05 | FR-UI-09, FR-AUD-01…06 | J-04, J-05 |
| SCR-09 | Settings & Governance | Preferences, roles, permissions, policy, security | PER-03 | FR-UI-10, FR-GOV-01…08 | J-05 |
| SCR-S1 | Onboarding | First run: profile, sandbox, LLM key, integrations | PER-03 | FR-UI-14 | J-05 |
| SCR-S2 | Connect integration (modal) | OAuth hand-off / token entry; scopes preview | PER-03 | FR-INT-01, FR-INT-07 | J-05, J-07 |
| SCR-S3 | Approval detail and edit | Full payload, edit mode, decision | PER-01 | FR-APR-02…05 | J-04 |
| SCR-S4 | Step detail drawer | Inputs, outputs, verification, audit IDs, retry | PER-02 | FR-UI-04, FR-ERR-03 | J-01, J-07 |

## 13. Low-Fidelity Wireframes

The wireframes use the synthetic Project Atlas sample data from the journeys document §1. **Legend:**

| Notation | Meaning |
|---|---|
| `[Button]` | Button |
| `( )` / `(•)` | Radio button |
| `▾` | Menu |
| `⚠HIGH` | High-impact risk badge |
| `◷` | Pending or awaiting |
| `◐` | Running |
| `✔` | Succeeded or verified |
| `✖` | Failed or rejected |
| `⊘` | Skipped or cancelled |
| `↻` | Retrying |

The nav rail is drawn only on the first wireframe; the remaining wireframes show only the canvas and the inspector.

### 13.1 SCR-01 Dashboard (normal state)

```text
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ ≡ AgentOS   [ Ctrl+K  Describe a goal…                                     ]  ● Online   🔔 3 │
├────────────────┬─────────────────────────────────────────────────────────────────────────────┤
│ ■ Dashboard    │ Dashboard                                              Mon 30 Nov 2026      │
│   Command      │                                                                             │
│   Runs         │ ┌─ Needs your decision ───────────────────┐ ┌─ Active runs ────────────────┐│
│   Approvals 3  │ │ ⚠HIGH Send invitation: Atlas sync       │ │ RUN-0142  Atlas sync + agenda││
│   Memory       │ │       Tue 8 Dec 10:00 GMT · 2 attendees │ │ ◷ Waiting for approval (3)   ││
│   Integrations │ │ ⚠HIGH Email agenda to Alex, Sam         │ │ 6 of 9 steps done · 2m 14s   ││
│   Audit        │ │ ⚠HIGH Post agenda in #atlas-dev         │ │ [Open run]                   ││
│   Settings     │ │ Expires in 13:42        [Review all →]  │ └──────────────────────────────┘│
│                │ └─────────────────────────────────────────┘                                 │
│                │ ┌─ Suggested for you ──────────────────────┐ ┌─ Integrations ───────────────┐│
│                │ │ ↺ You prepare the Atlas sync every Monday│ │ ✔ Google Workspace  Connected││
│                │ │   "Prepare this week's Atlas sync?"      │ │ ✔ Slack (Atlas Labs) Connected││
│                │ │   [Prepare]  [Not now]                   │ │ ✔ Local files  ~/AgentOS-Sand…││
│                │ │ ↺ Morning brief of client email + #support│ │ ○ Microsoft 365  Not in MVP  ││
│                │ │   [Prepare]  [Not now]                   │ │ [Manage]                     ││
│                │ └──────────────────────────────────────────┘ └──────────────────────────────┘│
│                │ ┌─ Recent activity ──────────────────────────────────────────────────────┐  │
│                │ │ 09:41  RUN-0142  Scheduler found 3 free slots next week                 │  │
│                │ │ 09:41  RUN-0142  Communication summarized 23 messages in #atlas-dev     │  │
│                │ │ 09:40  RUN-0141  ✔ Succeeded · Morning brief (4 steps, no approvals)    │  │
│                │ │ 08:55  Policy    Arjun changed files.delete tier: High-impact (v3 → v4) │  │
│                │ └─────────────────────────────────────────────────────────────────────────┘  │
│ Daniel ▾       │                                                                             │
│ Member         │                                                                             │
└────────────────┴─────────────────────────────────────────────────────────────────────────────┘
```

**Empty state (first run):**

```text
│ Dashboard                                                                                   │
│ ┌──────────────────────────────────────────────────────────────────────────────────────┐    │
│ │  Nothing has run yet.                                                                │    │
│ │  Describe a goal and AgentOS will plan it, show you the plan, and ask before         │    │
│ │  anything is sent or deleted.                                                        │    │
│ │  Try: "Summarize #atlas-dev from this week and the notes in Q3-notes"                │    │
│ │  [Open Command Center]        Integrations: 0 of 3 connected  [Connect]              │    │
│ └──────────────────────────────────────────────────────────────────────────────────────┘    │
```

### 13.2 SCR-02 AgentOS Command Center (plan-ready state)

```text
│ Command Center                                                                              │
│ ┌──────────────────────────────────────────────────────────────────────────────────────────┐│
│ │ Set up a 30-minute Project Atlas sync with Alex and Sam next week. Summarize what        ││
│ │ changed in #atlas-dev and the Q3 notes folder, email them the agenda, and post it in     ││
│ │ #atlas-dev.                                                               214 / 2000     ││
│ │                                                          [Clear]   [Plan  Ctrl+Enter]    ││
│ └──────────────────────────────────────────────────────────────────────────────────────────┘│
│ Understood as                                                                               │
│ (Alex Chen · London GMT) (Sam Patel · Bengaluru IST) (Next week 7–11 Dec) (30 min)          │
│ (#atlas-dev) (Q3-notes/) (Email) (Slack post)        Context used: 4 memories ▸              │
│                                                                                             │
│ Plan · RUN-0142 · 9 steps · 3 approvals needed                                              │
│ ┌────┬───────────────┬──────────────────────────────────────────┬─────────────┬───────────┐ │
│ │ S1 │ Memory        │ Recall Atlas team and preferences        │ Read        │ —         │ │
│ │ S2 │ Communication │ Read #atlas-dev from the last 7 days     │ Read        │ after S1  │ │
│ │ S3 │ File & Data   │ Summarize Q3-notes/ (3 files)            │ Read        │ after S1  │ │
│ │ S4 │ Scheduler     │ Find 30-min slots for 3 people next week │ Read        │ after S1  │ │
│ │ S5 │ Communication │ Write the agenda from S2 and S3          │ —           │ S2, S3    │ │
│ │ S6 │ Scheduler     │ Create event with Alex and Sam           │ ⚠HIGH       │ S4, S5    │ │
│ │ S7 │ Communication │ Email the agenda to Alex and Sam         │ ⚠HIGH       │ S4, S5    │ │
│ │ S8 │ Communication │ Post the agenda in #atlas-dev            │ ⚠HIGH       │ S4, S5    │ │
│ │ S9 │ Memory        │ Save what happened                       │ Write       │ S6–S8     │ │
│ └────┴───────────────┴──────────────────────────────────────────┴─────────────┴───────────┘ │
│ S2, S3 and S4 will run at the same time. Nothing is sent until you approve S6, S7 and S8.   │
│                                                                 [Cancel]    [Run plan]      │
```

**States:**

```text
PLANNING (skeleton)                         CLARIFYING                                 POLICY DENIAL
┌───────────────────────────────┐          ┌──────────────────────────────────┐       ┌────────────────────────────────┐
│ Supervisor is reading your    │          │ Which Alex do you mean?          │       │ ⛔ This plan can't run          │
│ goal and checking memory…     │          │ (•) Alex Chen · Design Lead      │       │ "Pay invoice #42" needs a       │
│ ▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒             │          │ ( ) Alex Rivera · Sales          │       │ financial action, which is      │
│ ▒▒▒▒▒▒▒▒▒▒▒▒                   │          │ ( ) Someone else: [__________]   │       │ blocked by policy.              │
│ ▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒         │          │                     [Continue]   │       │ [Edit goal]  [View policy]      │
└───────────────────────────────┘          └──────────────────────────────────┘       └────────────────────────────────┘
```

### 13.3 SCR-03 Task Execution Workspace (waiting-for-approval state)

```text
│ RUN-0142 · Atlas sync + agenda          ◷ Waiting for your approval (3)    [Graph] [Cancel run]│
│ Started 09:40:12 · 2m 14s · 6 of 9 steps done                                                │
│ ┌─ Timeline ──────────────────────────────────────────────────┐ ┌─ Step S4 ────────────────┐ │
│ │ 09:40:12 Supervisor understood the goal (4 memories used)    │ │ Scheduler · Read          │ │
│ │ 09:40:15 Supervisor made a 9-step plan                       │ │ calendar.query_freebusy   │ │
│ │ ✔ S1 Memory recalled Atlas team and preferences     0.4s     │ │ ✔ Succeeded · 1.9s        │ │
│ │ ┌ in parallel ───────────────────────────────────────────┐   │ │ Found 3 slots that fit    │ │
│ │ │ ✔ S2 Communication read 23 messages in #atlas-dev  2.8s │   │ │ Alex's morning preference │ │
│ │ │ ✔ S3 File & Data summarized 3 files in Q3-notes/   3.1s │   │ │ 1 Tue 8 Dec 10:00 GMT     │ │
│ │ │ ✔ S4 Scheduler found 3 free slots next week        1.9s │   │ │   = 15:30 IST  ★ chosen   │ │
│ │ └─────────────────────────────────────────────────────────┘   │ │ 2 Wed 9 Dec 09:30 GMT     │ │
│ │ ✔ S5 Communication wrote the agenda (5 items, 7 sources)     │ │ 3 Thu 10 Dec 11:00 GMT    │ │
│ │ ◷ S6 Create event with Alex and Sam           ⚠HIGH [Review] │ │ Inputs ▸ Output ▸ Audit ▸ │ │
│ │ ◷ S7 Email the agenda to Alex and Sam         ⚠HIGH [Review] │ └───────────────────────────┘ │
│ │ ◷ S8 Post the agenda in #atlas-dev            ⚠HIGH [Review] │                               │
│ │ ○ S9 Save what happened                waiting for S6–S8     │                               │
│ └──────────────────────────────────────────────────────────────┘                               │
```

**Completed: Partially succeeded**

```text
│ RUN-0142 · Atlas sync + agenda                    ◑ Partially succeeded                        │
│ 8 of 9 steps succeeded · 1 action rejected by you · 4m 02s · 2 recoveries · 6,812 tokens     │
│ ✔ Event created: Tue 8 Dec 10:00–10:30 GMT (15:30 IST) · verified in Google Calendar [Open] │
│ ✔ Email sent to Alex Chen, Sam Patel · verified in Sent                              [Open] │
│ ✖ Slack post rejected by you: "Post after the sync instead"                                 │
│ ✔ Saved to memory: 1 episode, 1 suggestion                                           [View] │
│ Was this run useful?  [👍]  [👎]  [Add a note…]                                              │
```

**Error card (step failed, auth):**

```text
│ ✖ S2 Communication couldn't read #atlas-dev                                                 │
│   Slack access has expired. S3 and S4 are continuing.                                        │
│   [Reconnect and retry]   [Skip this step]   Details ▸                                       │
```

### 13.4 SCR-04 Agent Activity & Orchestration View (live state)

```text
│ RUN-0142 · Orchestration                          [Timeline] [■ Graph]  Filter: [All agents ▾]│
│                                                                                              │
│   Supervisor ─────────────────────────────────────────────────────────────────────────────   │
│        │                                                                                     │
│     ┌──▼───┐       ┌──────────────┐                                                         │
│     │ S1 ✔ │──┬───▶│ S2 ◐ Comms   │──┐     ┌─────────┐       ┌────────────────┐              │
│     │Memory│  │    └──────────────┘  ├────▶│ S5 ○    │──┬───▶│ S6 ○ ⚠HIGH Sch.│──┐           │
│     └──────┘  ├───▶┌──────────────┐  │     │ Comms   │  ├───▶│ S7 ○ ⚠HIGH Com.│──┼──▶ S9 ○  │
│               │    │ S3 ◐ Files   │──┘     └─────────┘  ├───▶│ S8 ○ ⚠HIGH Com.│──┘   Memory │
│               │    └──────────────┘                     │    └────────────────┘              │
│               └───▶┌──────────────┐                     │  (S6–S8 also depend on S4)         │
│                    │ S4 ✔ Sched.  │─────────────────────┘                                    │
│                    └──────────────┘                                                         │
│ Lanes: ■ Memory  ■ Communication  ■ File & Data  ■ Scheduler     Now: 2 agents working       │
│ ◐ Communication: "Reading #atlas-dev for the last 7 days (14 of 23 messages)"               │
│ ◐ File & Data:   "Reading roadmap-q3.docx"                                                   │
```

### 13.5 SCR-05 Integrations Hub

```text
│ Integrations                                                    Policy allows: Google, Slack, Files │
│ ┌─ Google Workspace ─────────────────────┐ ┌─ Slack ─────────────────────────────────┐          │
│ │ ✔ Connected · daniel.okafor@example.com│ │ ⚠ Token expired · Atlas Labs (demo)     │          │
│ │ Scopes: gmail.readonly, gmail.compose, │ │ Scopes: channels:read, channels:history,│          │
│ │ calendar.readonly, calendar.events     │ │ chat:write, users:read                  │          │
│ │ Tools (7) ▸  [Disconnect]              │ │ Tools (3) ▸  [Reconnect] [Disconnect]   │          │
│ └────────────────────────────────────────┘ └─────────────────────────────────────────┘          │
│ ┌─ Local files ──────────────────────────┐ ┌─ Web research ──────────────────────────┐          │
│ │ ✔ ~/AgentOS-Sandbox/Atlas  (sandboxed) │ │ ✔ Search provider configured             │          │
│ │ Tools (5) ▸  [Change folder]           │ │ Tools (2) ▸                              │          │
│ └────────────────────────────────────────┘ └─────────────────────────────────────────┘          │
│ Coming later (not available in the MVP)                                                       │
│ ○ Microsoft 365   ○ Jira   ○ Salesforce   ○ MCP servers   ○ Google Drive                      │
│ ┌─ Tools: Google Workspace ───────────────────────────────────────────────────────────────┐  │
│ │ gmail.search_messages   Read         gmail.send_message       ⚠HIGH (needs approval)   │  │
│ │ gmail.get_message       Read         calendar.query_freebusy  Read                      │  │
│ │ gmail.create_draft      Write        calendar.create_event    Write / ⚠HIGH w/ attendees│  │
│ └──────────────────────────────────────────────────────────────────────────────────────────┘  │
```

**SCR-S2 Connect Slack (modal):**

```text
┌─ Connect Slack ────────────────────────────────────────────┐
│ Paste the bot token from your Slack app (starts with xoxb-).│
│ [••••••••••••••••••••••••••••••••••••]                      │
│ AgentOS will ask for: channels:read, channels:history,      │
│ chat:write, users:read. Posting always needs your approval. │
│ The token is stored in your system keychain, never in files.│
│                                  [Cancel]   [Connect]       │
│ ✖ That token was rejected by Slack (invalid_auth).          │
└─────────────────────────────────────────────────────────────┘
```

### 13.6 SCR-06 Semantic Memory

```text
│ Memory                       [ Search memory…  "alex meeting times"        ]  [+ Add memory]   │
│ Type: [All] [Preference] [Project] [Team] [Episode] [Feedback]    Status: [Active ▾]            │
│ ┌─ Needs your confirmation (2) ──────────────────────────────────────────────────────────────┐ │
│ │ Suggested · Preference  "Daniel prefers agendas as 5 bullet points"  from RUN-0142         │ │
│ │                                                        [Confirm] [Edit] [Dismiss]          │ │
│ └────────────────────────────────────────────────────────────────────────────────────────────┘ │
│ ┌──────────────┬───────────────────────────────────────────────┬────────────┬───────┬────────┐ │
│ │ Preference   │ Alex prefers meetings 09:00–12:00 Europe/London│ You        │ 6 runs│ [⋯]    │ │
│ │ Team         │ Sam Patel · Backend Engineer · reports to Daniel│ You        │ 9 runs│ [⋯]    │ │
│ │ Team         │ Alex Chen · Design Lead · London · @alex       │ You        │ 9 runs│ [⋯]    │ │
│ │ Project      │ Atlas: beta launch Q1 2027 · #atlas-dev · Q3-…  │ You        │ 7 runs│ [⋯]    │ │
│ │ Episode      │ RUN-0141 Morning brief: 12 emails, 3 need action│ RUN-0141   │ 1 run │ [⋯]    │ │
│ │ Feedback     │ "Don't post agendas in #general"               │ RUN-0133   │ 2 runs│ [⋯]    │ │
│ └──────────────┴───────────────────────────────────────────────┴────────────┴───────┴────────┘ │
│ Team view ▸  Daniel Okafor ── Alex Chen (peer) · Sam Patel (reports to Daniel)                  │
│ Only you can see your memory. Admins cannot read it.                                            │
```

### 13.7 SCR-07 Approval Center (pending, with detail SCR-S3)

```text
│ Approvals                        [Pending 3] [Decided]                                         │
│ ┌─ Queue ─────────────────────────────┐ ┌─ Email the agenda to Alex and Sam ───── ⚠HIGH ──────┐│
│ │ ● Email agenda to Alex, Sam   13:42 │ │ What will happen                                     ││
│ │   RUN-0142 · S7 · Gmail             │ │ From: daniel.okafor@example.com                      ││
│ │ ○ Create event: Atlas sync    13:42 │ │ To:   alex.chen@example.com, sam.patel@example.com   ││
│ │   RUN-0142 · S6 · Google Calendar   │ │ Subject: Project Atlas sync: agenda (Tue 8 Dec)      ││
│ │ ○ Post agenda in #atlas-dev   13:42 │ │ ┌──────────────────────────────────────────────────┐ ││
│ │   RUN-0142 · S8 · Slack             │ │ │ Hi Alex, Sam,                                    │ ││
│ │                                     │ │ │ Agenda for Tue 8 Dec, 10:00–10:30 GMT:           │ ││
│ │ Each action needs its own decision. │ │ │ 1. Beta blockers from #atlas-dev (3 open)        │ ││
│ │                                     │ │ │ 2. Q3 retro follow-ups …                (scroll) │ ││
│ └─────────────────────────────────────┘ │ └──────────────────────────────────────────────────┘ ││
│                                         │ Why approval: sends email to 2 people.               ││
│                                         │ Expires in 13:42 · sha256:9f2c…e41a                  ││
│                                         │ [Reject…]        [Edit]        [Approve and send]    ││
│                                         └──────────────────────────────────────────────────────┘│
```

**States:**

```text
EDITING                                  INVALIDATED (after edit)              EXPIRED
│ To: [alex.chen@example.com ×]          │ ⊘ Replaced by your edit             │ ⏱ Expired at 09:56
│     [sam.patel@example.com ×] [+]      │   New request below needs your      │ Nothing was sent.
│ Body: [editable text area……]           │   decision.                         │ [Request again]
│ [Cancel edit]   [Save and review]      │                                     │
REJECTED                                 APPROVED
│ ✖ Rejected by you · 09:47              │ ✔ Approved 09:46 → Sent → Verified in Sent 09:46:03
│ Reason: "Post after the sync instead"  │
```

### 13.8 SCR-08 Audit & Activity Logs

```text
│ Audit                     [Run: RUN-0142 ▾] [Agent: All ▾] [Type: All ▾] [Today ▾]   🛡 [Verify chain] │
│ 🛡 Verified: 1,284 events · last checked 09:50                                                    │
│ ┌──────┬──────────┬──────────────┬──────────────────────┬───────────────────────────────┬────────┐ │
│ │ Seq  │ Time     │ Actor        │ Event                │ Summary                       │ Hash   │ │
│ ├──────┼──────────┼──────────────┼──────────────────────┼───────────────────────────────┼────────┤ │
│ │ 1270 │ 09:40:12 │ Daniel       │ goal.submitted       │ "Set up a 30-minute…"         │ 3a91…  │ │
│ │ 1271 │ 09:40:15 │ Supervisor   │ plan.created         │ 9 steps, 3 approvals          │ 77c0…  │ │
│ │ 1272 │ 09:40:15 │ Governance   │ governance.decision  │ S6, S7, S8 need approval      │ b512…  │ │
│ │ 1279 │ 09:41:02 │ Governance   │ approval.requested   │ S7 gmail.send_message         │ 9f2c…  │ │
│ │ 1283 │ 09:46:01 │ Daniel       │ approval.approved    │ S7 hash matched               │ 1d4e…  │ │
│ │ 1284 │ 09:46:03 │ Executor     │ verification.passed  │ S7 message found in Sent      │ e0a7…  │ │
│ └──────┴──────────┴──────────────┴──────────────────────┴───────────────────────────────┴────────┘ │
│ Decision tree · RUN-0142                                                                          │
│ goal.submitted ─ goal.interpreted ─ plan.created ┬ S6 ─ governance ─ approval ✔ ─ tool ✔ ─ verify ✔│
│                                                  ├ S7 ─ governance ─ approval ✔ ─ tool ✔ ─ verify ✔│
│                                                  └ S8 ─ governance ─ approval ✖ (rejected)          │
```

**Broken-chain alert:**

```text
│ ⛔ Audit chain broken at event #1031 (2026-11-27 14:02). Events after #1031 can't be trusted. │
│    [Show event #1031]   [Export report] (P1)                                                  │
```

### 13.9 SCR-09 Settings & Governance (Admin view)

```text
│ Settings & Governance            [Profiles & roles] [■ Policy] [Preferences] [AI model] [Security] │
│ Policy v4 · changed by Arjun Mehta 08:55 today                                    [View history]  │
│ ┌──────────────────────────┬───────────────┬──────────────────────┬─────────────────────────────┐ │
│ │ Tool                     │ Integration   │ Risk tier            │ Rule                        │ │
│ ├──────────────────────────┼───────────────┼──────────────────────┼─────────────────────────────┤ │
│ │ gmail.send_message       │ Google        │ [High-impact ▾]      │ Always needs approval       │ │
│ │ calendar.create_event    │ Google        │ [Write / High ▾]     │ Needs approval w/ attendees │ │
│ │ slack.post_message       │ Slack         │ [High-impact ▾]      │ Always needs approval       │ │
│ │ files.delete             │ Local files   │ [High-impact ▾]      │ Always needs approval       │ │
│ │ financial.*              │ —             │ 🔒 Blocked           │ Can't be changed in the MVP │ │
│ └──────────────────────────┴───────────────┴──────────────────────┴─────────────────────────────┘ │
│ Approval expiry: [15 min ▾]     Auto-run plans with only Read steps: [ Off ]                       │
│ Unknown or new tools: High-impact (deny until reviewed) 🔒                                        │
│                                                                   [Discard]   [Save as v5]        │
```

**Member view (read-only):**

```text
│ 🔒 Only an Admin can change policy. You can see what needs approval and why.                    │
│ (all selects shown as plain text; no Save button)                                               │
```

### 13.10 SCR-S1 Onboarding (first run)

```text
┌──────────────────────── Welcome to AgentOS ────────────────────────┐
│ Step 1 of 4 · Your profile                                         │
│ Name [Arjun Mehta            ]   You'll be the Admin of this device│
│ Step 2 · Folder AgentOS may use   [~/AgentOS-Sandbox/  Choose…]    │
│ Step 3 · AI model  Provider [Choose ▾]  API key [••••••••]  [Test] │
│ Step 4 · Connect apps  [Connect Google]  [Connect Slack]  (skip)   │
│                                             [Back]   [Finish]      │
└────────────────────────────────────────────────────────────────────┘
```

## 14. High-Fidelity Design Specifications

These specifications use the tokens from §8–§10 at the 1440 × 900 reference layout. The clickable prototype (§15) implements them, so it is the visual reference for colour, type and spacing.

| Screen | Layout | Key specifications |
|---|---|---|
| Shell | Rail 232 px; top bar 56 px; canvas padding 24 px; inspector 380 px | Rail item 36 px high, radius 6, active item `--surface-2` fill + 2 px `--accent` left indicator; Approvals badge is a `--warn` pill with tabular-nums |
| SCR-01 | 12-column grid: row 1 = 8/4 (Needs your decision / Active runs); row 2 = 8/4 (Suggested / Integrations); row 3 = 12 (Recent activity) | Panel radius 10, 1 px `--border`, padding 16; each decision row 56 px with a RiskBadge on the left and the expiry in mono on the right |
| SCR-02 | Composer max width 880 px, centred in the canvas; plan table below at the same width | Composer min height 96 px, radius 10, focus ring 2 px accent; interpretation chips 28 px; plan rows 44 px; High-impact rows carry a 3 px `--danger` left edge; the "3 approvals needed" line uses `--warn`; **Run plan** is the primary button (36 px, accent) |
| SCR-03 | Timeline (fluid) + inspector (380 px) | Parallel group drawn as an inset `--surface-2` block labelled "In parallel"; step rows 40 px; the running row shows a 1.2 s shimmer on its status pill (disabled with reduced motion); the outcome header uses Display 28/36 with a StatusPill |
| SCR-04 | Graph canvas (fluid; horizontal scroll inside its container) | Nodes 184 × 112 (agent line, title clamped to two lines, StatusPill), radius 10, 2 px state ring; edges attach at the node's vertical centre; edges 1.5 px `--border`, active edges `--accent`; lanes coloured by agent with neutral tints only (state colour stays on the ring) |
| SCR-05 | Cards in a 2-column grid (6/6) | Card padding 16; status line with icon + label; scopes in mono 12; roadmap items as 32 px disabled chips labelled "Not available in MVP" |
| SCR-06 | Toolbar (search 480 px + type segmented control) + table | Suggested block uses `--warn-bg`; row 44 px; type tags are 22 px neutral pills (type is not a status, so no semantic colour) |
| SCR-07 | Queue (360 px) + detail (fluid) | The payload preview is the dominant element: body in a 1 px bordered `--surface` block, max height 320 px with internal scroll; buttons right-aligned in the order Reject (secondary danger), Edit (secondary), **Approve and send** (primary); approve is never focused by default |
| SCR-08 | Filter bar + table + decision tree panel | Mono for seq, time and hash; ChainStatus banner uses `--ok-bg` or `--danger-bg` |
| SCR-09 | Tabs + forms/tables | Read-only mode replaces controls with text and shows a lock notice; Blocked rows use a lock icon and are non-interactive |

## 15. Interactive Prototype Specifications

**Status: built.** The prototype is at `docs/product/prototype/`: `index.html`, `styles.css`, `data.js`, `screens.js` and `flow.js`. It uses vanilla HTML, CSS and JavaScript with no dependencies, no network access and no build step, and it opens directly from disk. A permanent banner reads: **"Design prototype: sample data, no real agents or integrations."**

### 15.1 Routes

Routes are hash-based.

| Route | Screen |
|---|---|
| `#dashboard` (default) | SCR-01 |
| `#command` | SCR-02 |
| `#run` | SCR-03 (with the SCR-S4 step drawer) |
| `#graph` | SCR-04 |
| `#integrations` | SCR-05 (with the SCR-S2 connect modal) |
| `#memory` | SCR-06 |
| `#approvals` | SCR-07 (with SCR-S3 detail and edit) |
| `#audit` | SCR-08 |
| `#governance` | SCR-09 |
| `#onboarding` | SCR-S1 |

### 15.2 Prototype controls panel

The panel is opened from the top-bar button.

| Control | Effect |
|---|---|
| **Play flagship flow (W-01)** | Resets and opens the Command Center with the W-01 goal filled in |
| **Reset** | Restores the initial sample data |
| **Role** | Admin / Member / Auditor: switches read-only states on Settings and Approvals |
| **Screen state** | Normal / Empty / Loading / Error for the current screen |
| **Inject failure: Slack token expired at S2** | Demonstrates J-07 |
| **Expire pending approvals** | Demonstrates EXPIRED |
| **Tamper with audit log** | Demonstrates a broken chain |
| **Theme** | System / Light / Dark |

### 15.3 Primary flow (J-01) and transitions

| # | User action | Prototype response | Transition |
|---|---|---|---|
| 1 | Clicks **Plan** in the Command Center | Planning skeleton (1.2 s) → interpretation chips → 9-step plan with "3 approvals needed" | Fade-in 200 ms |
| 2 | Clicks **Run plan** | Navigates to `#run`; S1 runs (0.8 s) | Route change; timeline rows appear as their state changes |
| 3 | — | S2, S3 and S4 run **in parallel** (1.6–2.6 s), then S5 (1.2 s) | Status pills update; `#graph` mirrors the same state |
| 4 | — | S6, S7 and S8 enter *Awaiting approval*; toast "3 actions need your approval"; Approvals badge = 3; the run header shows *Waiting for your approval* | Toast slides in 200 ms |
| 5 | Opens `#approvals`; selects an item | The detail shows the exact payload, expiry countdown and sample hash | Selection highlight |
| 6a | **Approve** | The step goes Executing → Verifying → Succeeded (0.6 s each); audit events appended | Pill transitions |
| 6b | **Edit** → changes the text → **Save and review** | The old request shows *Invalidated*; a new pending request appears with a new hash | Inline swap |
| 6c | **Reject** → enters a reason → confirm | The step shows *Rejected*; nothing executes | Inline |
| 7 | All three decided | S9 runs; the run ends **Succeeded** (all approved) or **Partially succeeded** (any rejected or expired) with the outcome summary and a feedback prompt | Outcome header |
| 8 | Opens `#audit` | Events from the flow are listed; **Verify chain** recomputes the sample chain | — |

**Failure path (J-07).** With *Inject failure* on:
- S2 fails with class `auth` and shows the error card; S3 and S4 continue.
- **Reconnect and retry** opens the SCR-S2 modal; after **Connect**, S2 re-runs and the flow continues.

**Hashes.** The prototype's hashes are a **non-cryptographic sample function**, labelled "sample hash (prototype)". The product uses SHA-256 (FR-APR-04, FR-AUD-03).

## 16. Interaction and State Specifications

### 16.1 Step state machine (UI)

```mermaid
stateDiagram-v2
  [*] --> Pending
  Pending --> Blocked: dependencies not done
  Blocked --> Pending: dependencies succeeded
  Blocked --> Skipped: a dependency failed
  Pending --> Running
  Running --> AwaitingApproval: High-impact
  AwaitingApproval --> Executing: approved
  AwaitingApproval --> Rejected: rejected
  AwaitingApproval --> Expired: 15 min
  Running --> Executing: Read or Write
  Executing --> Verifying
  Verifying --> Succeeded: verifier ok
  Verifying --> Failed: verifier mismatch
  Executing --> Retrying: transient error
  Retrying --> Executing
  Executing --> Failed: budget exhausted or non-transient
  Failed --> Pending: user retries
  Succeeded --> [*]
  Rejected --> [*]
  Expired --> [*]
  Skipped --> [*]
```

### 16.2 State-to-visual mapping

| State | Icon | Label (UI copy) | Colour token | Motion |
|---|---|---|---|---|
| Pending | ○ | Waiting | `--fg-muted` | — |
| Blocked | ○ (dashed) | Waiting for S4, S5 | `--fg-muted` | — |
| Running | ◐ | Working | `--accent` | shimmer 1.2 s |
| Awaiting approval | ◷ | Needs your approval | `--warn` | — |
| Executing | ◐ | Doing it now | `--accent` | shimmer |
| Verifying | ◐ | Checking it worked | `--accent` | shimmer |
| Retrying | ↻ | Retrying (1 of 2) | `--warn` | — |
| Succeeded | ✔ | Done · verified | `--ok` | — |
| Failed | ✖ | Failed | `--danger` | — |
| Rejected | ✖ | Rejected by you | `--danger` | — |
| Expired | ⏱ | Expired | `--warn` | — |
| Skipped / Cancelled | ⊘ | Skipped / Cancelled | `--fg-muted` | — |

### 16.3 Key interactions

| Interaction | Specification |
|---|---|
| Plan | Ctrl+Enter or the **Plan** button. Disabled when the input is empty or over 2,000 characters, or when offline |
| Run plan | Primary button; it is the only way to start, except the auto-run setting (Read-only plans, D-02) |
| Approve | Requires a pointer click or Space/Enter **on the focused button**. The button is never focused automatically, and an approval card has no keyboard shortcut |
| Reject | Opens an inline reason field (optional) → **Reject action** |
| Edit | Switches the payload to editable fields → **Save and review** → new request (old one *Invalidated*) |
| Cancel run | ConfirmDialog: "Cancel RUN-0142? Pending approvals will be cancelled. Nothing more will be sent." |
| Delete memory | ConfirmDialog; the item is removed from the list with toast "Memory deleted" and **Undo** for 5 s (local undo before commit) |
| Toasts | Approval toasts persist until the approval is opened; other toasts auto-dismiss after 5 s |

## 17. Responsive Behaviour

AgentOS is desktop-first, with a minimum window of 1024 × 700.

| Window width | Layout |
|---|---|
| ≥ 1440 | Rail expanded (232) · canvas · inspector docked (380) |
| 1280–1439 | Rail expanded · inspector docked at 340 |
| 1024–1279 | Rail collapsed to icons (64) with tooltips · inspector as an overlay drawer · Dashboard switches to single-column stacking for row 2 · SCR-07 queue collapses above the detail |
| < 1024 | Not supported in the MVP; the window can't be resized below the minimum. The *prototype* stacks to one column at phone widths so it stays viewable |

Tables scroll horizontally inside their own container and never the page. Graph (SCR-04) pans inside its canvas.

## 18. Accessibility

| Check | Specification | Requirement |
|---|---|---|
| Contrast | Text ≥ 4.5:1 in both themes (§10 tokens are tuned for this); glyphs ≥ 3:1 | NFR-A11Y-01 |
| Keyboard | Every control is reachable in a logical order; visible focus ring (2 px accent + 2 px offset); Esc closes overlays; focus is trapped in modals and returned afterwards | NFR-A11Y-01 |
| Approval safety | No default focus on Approve; each High-impact decision is a separate explicit activation | FR-APR-07 |
| Screen readers | Landmarks (nav, main, complementary); plan as an ordered list; live regions: `aria-live="polite"` for step progress, `aria-live="assertive"` for new approvals; StatusPill has text, so it is never icon-only | NFR-A11Y-03 |
| Colour independence | Icon + label on every state and risk badge | NFR-A11Y-02 |
| Motion | `prefers-reduced-motion` removes the shimmer and slide transitions | NFR-A11Y-03 |
| Text | Body 14 px minimum; resizable to 200% without loss of function (the canvas reflows) | NFR-A11Y-01 |
| Time | Approval expiry is shown in text with a 2-minute warning; expiry is long enough (15 min) and adjustable by an Admin | FR-APR-06 |

## 19. Empty States

| Screen | Copy (headline · body) | Action |
|---|---|---|
| SCR-01 | "Nothing has run yet." · "Describe a goal and AgentOS will plan it, show you the plan, and ask before anything is sent or deleted." | Open Command Center · Connect apps |
| SCR-02 | (Composer with examples) "Try: Summarize #atlas-dev from this week…" | Example chips fill the composer |
| SCR-03/04 | "No run selected." · "Start one from the Command Center." | Open Command Center |
| SCR-05 | "No apps connected." · "Connect Google or Slack so agents can work across them. Every send or post still needs your approval." | Connect Google · Connect Slack |
| SCR-06 | "AgentOS doesn't remember anything yet." · "Add people, projects and preferences, or let AgentOS suggest them after your runs. You confirm each suggestion." | Add memory |
| SCR-07 | "No approvals waiting." · "When an agent wants to send, post, invite or delete, it will ask here first." | — |
| SCR-08 | "No activity recorded yet." · "Every goal, decision and action will appear here, in order, with a tamper check." | — |
| SCR-09 | n/a (always has defaults) | — |

## 20. Loading States

| Context | Treatment | Copy |
|---|---|---|
| Planning | Skeleton of 3 plan rows + shimmer (static if reduced motion) | "Supervisor is reading your goal and checking memory…" |
| Screen data | Skeleton rows matching the final layout (no layout shift) | — |
| Step running | Status pill shimmer + agent status line | e.g. "Communication is reading #atlas-dev (14 of 23 messages)" |
| Connecting an integration | Button spinner + "Waiting for you to finish in the browser…" | Cancel available |
| Verify chain | Determinate progress "Checking 1,284 events…" | — |

## 21. Error States

| Error | Where | Copy pattern (cause → action) |
|---|---|---|
| Step failed (auth) | Workspace error card | "Slack access has expired. S3 and S4 are continuing." → **Reconnect and retry** · Skip this step |
| Step failed (verification) | Workspace | "We couldn't confirm the email was sent." → **Check Gmail** · **Retry** (needs a new approval) |
| Policy denial at plan time | Command Center | "This plan can't run. 'Pay invoice' needs a financial action, which is blocked by policy." → Edit goal · View policy |
| Plan invalid (3 attempts) | Command Center | "AgentOS couldn't turn this into a plan. Try naming the people, the time and the apps." → Edit goal |
| LLM unavailable | Command Center / Workspace | "The AI model isn't responding right now. Nothing was sent." → Retry |
| Offline | Top bar + Command Center | "You're offline. You can still browse memory, runs and audit." → (Plan disabled) |
| Token rejected | Connect modal | "That token was rejected by Slack (invalid_auth). Check that it starts with xoxb-." |
| Broken audit chain | Audit | "Audit chain broken at event #1031. Events after #1031 can't be trusted." → Show event |
| Save failed (Settings) | Settings | "Policy wasn't saved: the file is read-only. Nothing changed." → Retry |
| Permission denied (role) | Any Admin control | "Your role can't change policy." (control shown read-only) |

## 22. Approval States

| State | Visual | Allowed actions | Copy |
|---|---|---|---|
| Pending | `--warn` pill "Needs your approval"; countdown | Approve · Edit · Reject | "Expires in 13:42" |
| Pending (≤ 2 min) | Countdown in `--warn`, bold; toast | same | "Expires in 1:58" |
| Editing | Fields editable; the hash line reads "Will change after you save" | Save and review · Cancel edit | — |
| Approved → executing | `--accent` pill "Doing it now" | — | — |
| Approved → verified | `--ok` pill "Done · verified" + link | Open in app | "Verified in Sent 09:46:03" |
| Rejected | `--danger` pill "Rejected by you" + reason | — | — |
| Expired | `--warn` pill "Expired" | Request again | "Nothing was sent." |
| Invalidated | `--fg-muted` "Replaced by your edit" | (see the new request) | — |
| Read-only (Auditor) | Buttons hidden; notice | — | "Auditors can view approvals but can't decide them." |

**Rule.** A High-impact action is never rendered in a state that looks approved before the user has decided. There are no pre-checked boxes, no "approve all" control and no auto-approve countdown.

## 23. Agent Execution States

| Level | States shown | Where |
|---|---|---|
| Run | Planning · Clarifying · Plan ready · Running · Waiting for your approval · Retrying · Succeeded · Partially succeeded · Failed · Cancelled | Run header, Dashboard card, run list |
| Step | §16.2 table | Plan preview, timeline, graph, drawer |
| Agent | Idle · Working (with status line) · Waiting (for dependency or approval) | Orchestration View lane headers; "Now: 2 agents working" |
| Supervisor decisions | Understood the goal · Made a plan · Re-planned (with reason) · Finished (outcome) | Timeline entries with the Supervisor chip |

**Run outcome summary.** It always lists:
- every side-effect step, with its verification result and a link to the created object;
- every rejected, expired or failed step, with the reason;
- metrics: duration, steps, recoveries, tokens.

## 24. Design-to-Development Handoff

| Item | Handoff |
|---|---|
| Tokens | §8 table → `src/renderer/styles/tokens.css` (proposed path). `prototype/styles.css` contains the same values as CSS custom properties |
| Components | §11 → React components: `GoalComposer`, `InterpretationSummary`, `ClarificationCard`, `StepCard`, `AgentChip`, `RiskBadge`, `StatusPill`, `ApprovalCard`, `TimelineEvent`, `DagNode`, `MemoryItemCard`, `IntegrationCard`, `AuditRow`, `ChainStatus`, `PolicyRuleRow`, `EmptyState`, `LoadingSkeleton`, `ErrorPanel`, `Toast`, `ConfirmDialog`, `InspectorDrawer` |
| Graph | SCR-04 is built with `@xyflow/react` (MIT): node = DagNode, edges from `depends_on` |
| Data per screen | Screen → proposed API (PRD Appendix B): SCR-01 `/api/runs?active`, `/api/approvals?status=pending`, `/api/recommendations`, `/api/integrations` · SCR-02 `POST /api/runs`, `/clarifications`, `/start` · SCR-03/04 `GET /api/runs/{id}` + SSE `/events` · SCR-05 `/api/integrations`, `/api/tools` · SCR-06 `/api/memory` · SCR-07 `/api/approvals`, `/decision` · SCR-08 `/api/audit`, `/api/audit/verify` · SCR-09 `/api/policy`, `/api/profiles` |
| Live events | SSE event names mirror the audit event types (PRD §23.2) |
| Copy | All UI copy in §13 and §19–§22 is the starting copy deck |
| Acceptance | Each screen satisfies its FR-UI requirement (PRD §12.12) and the §18 checklist |
| Traceability | Screen ↔ requirement ↔ journey in `AGENTOS_REQUIREMENTS_TRACEABILITY.md` |
| What not to copy from the prototype | Scripted timings, the sample hash function, the controls panel and the banner are prototype-only
