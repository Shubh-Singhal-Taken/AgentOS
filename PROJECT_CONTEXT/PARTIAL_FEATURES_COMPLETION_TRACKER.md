# AgentOS Partial Features Completion Tracker

Last updated: 2026-12-07 (W01-W04 and W05-A implementations with local automated validation).

## Status meanings

- **NOT_STARTED**: implementation has not begun.
- **PARTIALLY_IMPLEMENTED**: some surrounding functionality exists, but the workstream is incomplete.
- **IMPLEMENTED**: the scoped implementation is present, without sufficient test evidence yet.
- **TESTED**: focused and regression automated tests pass; live/external acceptance is not implied.
- **VERIFIED**: applicable acceptance behavior has additionally been demonstrated with direct evidence.

Original statuses below use the assignment and inspected baseline. W04 is **NOT_STARTED** for replanning itself, although bounded retry and failure reporting already exist. Baseline evidence was 307 passing backend tests, passing desktop build/typecheck, and a recorded benchmark with 20/20 valid plans but 6/20 verified completions. Current statuses for W02-W09 remain unchanged by W01; no claim is made that their missing work was implemented or reassessed.

## Workstream index

| ID | Workstream | Original status | Current status | Scope note |
|---|---|---|---|---|
| W01 | AI Agents and Specialized Execution | PARTIALLY_IMPLEMENTED | **TESTED** | Specialized worker registry, typed result envelopes, boundary validation and tests completed; live providers not exercised. |
| W02 | Structured Goal Interpretation | PARTIALLY_IMPLEMENTED | **TESTED** | Typed interpretation, clarification rebuilding, persistence, provider wiring and tests completed; no live provider evidence. |
| W03 | Tool Output Validation | PARTIALLY_IMPLEMENTED | **TESTED** | All 22 tool schemas, executor validation, safe failure metadata and tests completed; no live connector evidence. |
| W04 | Automatic Replanning and Self-Correction | NOT_STARTED | **TESTED** | Bounded persistent recovery, fresh approvals, migration 6 and 17 tests completed; no live replanner evidence. |
| W05 | Execution Budgets and Reliability | PARTIALLY_IMPLEMENTED | **TESTED** | W05-A budgets/accounting/admission and W05-B idempotency, lost-response recovery, fresh-approval action retry and request-again both TESTED (migration 8); no live connector evidence. |
| W06 | Automatic Memory and Adaptation | PARTIALLY_IMPLEMENTED | **TESTED** | Secret refusal, Episode memory, suggestions + confirm/dismiss, similarity de-dup, version history/restore, per-run usage provenance, team directory, semantic recurring goals, dismiss/snooze and successful-plan reuse (migrations 9-10); backend only, UI is W08; no live model evidence. |
| W07 | Privacy and Security Completion | PARTIALLY_IMPLEMENTED | **TESTED** | Audit minimisation (excerpt + length + SHA-256), wider free-text secret redaction, deterministic financial blocking, run and profile deletion, versioned policy with restore (migration 11), cross-profile/role authorization, prompt-injection, malformed-input and on-disk restart tests; backend only, delete/history UI is W08. |
| W08 | Desktop UI Completion | PARTIALLY_IMPLEMENTED | **TESTED** | IPC allowlist + typed API for W05-W07 routes; QUEUED/limits/resources/replan history/memory used/delete run (Workspace), request-again (Approval Center), audit filters (backend-filtered), recommendation dismiss/snooze, memory suggestions/history/usage/team directory, policy history/restore and profile deletion; 77 component tests, typecheck, build and Electron smoke pass; not checked interactively by a person. |
| W09 | Benchmark and Functional Reliability | PARTIALLY_IMPLEMENTED | PARTIALLY_IMPLEMENTED | Root causes fixed; failure-injection, false-success and 100% approval-enforcement tests; memory retrieval measured. Live rerun 2026-12-25 (Claude Sonnet via a local CLI bridge): **20/20 valid plans, 9/20 verified completions (every case runnable here; 0 unexpected tools, was 4), median planning 8.587 s** (was 20.791 s). 11 cases blocked only by unconnected Google/Slack/web accounts, so >=16/20 and live approval gates remain unmeasured. |

## W01 - AI Agents and Specialized Execution

### Original status and missing functionality

**Original status: PARTIALLY_IMPLEMENTED.**

The catalog constrained agent names and tool ownership, and the executor already provided planning, dependency scheduling, governance, approvals and retries. However, every tool-less step used one generic reasoner prompt. There were no role-specific worker definitions or Pydantic result envelopes, no structured-output validation at the agent boundary beyond checking fields referenced by later templates, and no explicit `step.dispatched` audit event.

### Implementation completed

- Added a provider-independent `WorkerRegistry` and `SpecializedWorker` factory around the existing `ReasonerFactory` protocol.
- Added clear responsibilities, instructions and exact static tool allowlists for Communication, Scheduler, File & Data, Research and Memory.
- Added Pydantic result envelopes with common `summary`, `content` and downstream `fields`, plus role-specific typed metadata:
  - Communication: category, action items and permalinks.
  - Scheduler: timezone-aware slots with chronological validation and conflicts.
  - File & Data: file references and extracted rows.
  - Research: findings requiring at least one HTTP(S) source URL per finding.
  - Memory: typed candidates and source memory IDs.
- Added optional worker instructions and JSON schema to `ReasoningRequest` with backward-compatible defaults; the LangChain reasoner renders them without changing provider selection.
- Reasoning responses must now be non-empty JSON matching the selected worker schema. Empty, non-JSON, overlong, extra-field, type-invalid and missing-downstream-field responses become honest `validation` step failures.
- Validated envelopes become the existing downstream shapes: `content` remains a string for ordinary outputs, while `fields` remains a dictionary when later templates address fields. No UI/report/template migration is required.
- Tool steps remain in the governed executor. The executor selects the assigned worker, audits `step.dispatched`, rechecks the static worker allowlist, then follows the existing policy and exact-payload approval paths.
- Provider exceptions remain `llm_unavailable`; malformed output is not converted into success and dependent actions are skipped.

### Files modified by W01

- `backend/agentos/orchestration/workers.py` - **new** worker definitions, registry, result schemas and validation.
- `backend/agentos/orchestration/reasoning.py` - optional worker instructions/output schema on the existing request.
- `backend/agentos/llm/reasoner.py` - role instructions and schema rendering in model prompts.
- `backend/agentos/orchestration/executor.py` - worker selection, dispatch audit, allowlist check and validated-result propagation.
- `backend/tests/test_workers.py` - **new** focused worker tests with fake reasoner responses.
- `backend/tests/test_executor.py` - structured scripted responses and worker execution/failure/allowlist integration tests.
- `PROJECT_CONTEXT/PARTIAL_FEATURES_COMPLETION_TRACKER.md` - this tracker.

No catalog, governance, approval, database, planner-state, frontend, packaging or release file was changed by W01. Existing modifications in those files were preserved.

### Tests added

Seventeen new pytest cases/items cover:

- Selection and execution for all five supported workers.
- Role-specific instructions and JSON schema prompt injection.
- Exact parity between worker allowlists and catalog ownership.
- Execution-time rejection of a tampered agent/tool assignment.
- String/dictionary downstream output compatibility.
- Empty, plain-text, missing-field, extra-field and schema-invalid output.
- Missing fields required by later steps.
- Unsourced research findings and chronologically invalid meeting slots.
- Provider failure propagation.
- Dispatch auditing and prevention of dependent approvals/tool calls after worker failure.

### Commands and results

Run from `D:\Projects\AgentOS\backend` unless noted:

1. Baseline, before W01 edits:
   - `uv run pytest tests/test_reasoner.py tests/test_executor.py tests/test_plan_validation.py -q`
   - **51 passed in 4.71s**.
2. Focused W01/regression suite:
   - `uv run pytest tests/test_workers.py tests/test_reasoner.py tests/test_executor.py tests/test_step_retry.py tests/test_plan_validation.py -q`
   - **74 passed in 1.70s**.
3. Full backend suite:
   - `uv run pytest`
   - **324 collected; 324 passed in 23.14s** (final run; an earlier full run also passed in 11.65s).
4. Whitespace check from `D:\Projects\AgentOS`:
   - `git diff --check -- backend/agentos/llm/reasoner.py backend/agentos/orchestration/reasoning.py backend/agentos/orchestration/executor.py backend/agentos/orchestration/workers.py backend/tests/test_executor.py backend/tests/test_workers.py`
   - **No whitespace errors** (only line-ending normalization warnings from repository configuration).

No live benchmark, live LLM call or external-service test was run.

### Blockers and remaining limitations

- **No implementation or test blockers.** W01 is fully covered by the local fake-reasoner unit/integration suite and the full backend regression suite.
- Status is **TESTED**, not **VERIFIED**: live provider structured-output reliability and real end-to-end workflows were intentionally not exercised.
- Schemas validate structure and selected invariants, not semantic truth. For example, source URLs are required and instructions require URLs from inputs, but proving factual grounding still needs live/semantic evaluation.
- Worker responses are requested with a provider-independent JSON-schema prompt and validated locally; native provider structured-output enforcement was not introduced.
- Automatic replanning, execution budgets, goal interpretation, production tool-result validation, post-run memory automation and UI changes remain in their respective workstreams.

### W02/W03 integration notes

- **W02:** `ReasoningRequest` remains backward-compatible and can later carry or render a typed `GoalInterpretation`. No database migration or planner-goal interpretation was added in W01.
- **W03:** the worker envelope's `fields` object is the integration point for typed hand-offs into later tool arguments. Production `ToolSpec.returns` values and tool outputs remain unchanged and still require W03 schemas/validation. W01 validates only tool-less agent responses, not integration results.

**W01 feature status: TESTED.**


## W02 - Structured Goal Interpretation

### Original status and missing functionality

**Original status: PARTIALLY_IMPLEMENTED.** Planning and CLARIFYING existed, but there was no typed GoalInterpretation, no persisted extraction artifact, no source-grounded validation before planning, and no interpretation context supplied to the planner or W01 workers.

### Implementation completed

- Added a provider-independent Pydantic GoalInterpretation covering people, timezone-aware dates/times, IANA timezones or UTC offsets, channels, constraints, entities, expected outcomes, missing information and ambiguities.
- Added exact raw-excerpt provenance for goal/clarification sources, interpreter provenance, clarification-round metadata and explicit resolution status.
- Added validation that rejects malformed schemas, naive date-times, invalid time ranges/timezones, ungrounded people/channels/entities/ambiguity candidates, inconsistent resolution states and oversized context. Validation errors do not echo extracted values.
- PlanningService performs interpretation and grounding validation before creating a plan draft, with one bounded malformed/incorrect-output retry. Two invalid attempts end the run as interpretation_invalid without invoking the planner.
- Required unresolved people/times/channels/other information use the existing CLARIFYING state. Every answer triggers a fresh interpretation built from the original goal and all answers, up to the existing three-round limit.
- Added optional interpretation context to PlanRequest and ReasoningRequest. Production planner and W01 worker prompts receive bounded validated JSON context; existing scripted constructors remain compatible.
- Added LangChainGoalInterpreter and interpreter_factory through the existing provider settings. AppServices.default and both live entry-point scripts always wire interpretation; no production fallback or mock is used.
- Interpretation audit events contain status/count metadata only, not extracted values. Clarification questions remain on the run using the existing flow.
- Run API responses now include an additive nullable interpretation field; existing goal submission, states, steps and other response fields are unchanged. No frontend files were modified by W02.

### Migration and API impact

- Added migration **5**: `ALTER TABLE runs ADD COLUMN interpretation_json TEXT`.
- Existing v4 databases migrate in place; existing runs retain their data and have NULL interpretation.
- `RunView` reloads and validates stored interpretation JSON. The API serializes it additively through the existing run endpoints.
- No route, request schema, goal submission behavior or frontend contract was removed or narrowed.

### Files modified by W02

New files:

- `backend/agentos/orchestration/goal.py` - typed contract, provenance and grounding validation.
- `backend/agentos/llm/interpreter.py` - production LangChain interpreter and prompts.
- `backend/tests/test_goal_interpretation.py` - 17 focused fake-interpreter/provider and real-migration tests.

Modified files:

- `backend/agentos/orchestration/planner.py` - interpretation-first planning, retry, clarification rebuild, persistence and RunView/PlanRequest context.
- `backend/agentos/orchestration/reasoning.py` - optional worker interpretation context.
- `backend/agentos/orchestration/executor.py` - persisted interpretation passed to W01 workers.
- `backend/agentos/llm/generator.py` - planner interpretation prompt context.
- `backend/agentos/llm/reasoner.py` - worker interpretation prompt context.
- `backend/agentos/llm/providers.py` - production interpreter factory.
- `backend/agentos/services.py` - production AppServices wiring.
- `backend/agentos/migrations.py` - migration 5.
- `backend/scripts/benchmark.py` and `backend/scripts/live_check.py` - interpretation wiring for live entry points; neither was run.
- `PROJECT_CONTEXT/PARTIAL_FEATURES_COMPLETION_TRACKER.md` - additive W02 evidence.

No W03 tool-result schema, replanning, budget, automatic-memory, frontend, installer, release, Linux, branding or P1/P2 work was implemented.

### Tests added and commands/results

Seventeen new pytest items cover valid extraction, malformed and schema-valid incorrect responses, required/ambiguous people/times/channels, required missing data, two-round clarification rebuilding with all answers, persistence/reload, real on-disk v4-to-v5 migration preserving a run, additive API compatibility, planner consumption, W01 worker receipt, provider-factory construction and interpreter prompts.

Run from `D:\Projects\AgentOS\backend`:

1. W02-only suite:
   - `uv run pytest tests/test_goal_interpretation.py -q`
   - **17 passed in 13.72s**.
2. Combined W01/W02 and provider/API regression suite:
   - `uv run pytest tests/test_goal_interpretation.py tests/test_planner.py tests/test_workers.py tests/test_executor.py tests/test_api_runs.py tests/test_providers.py -q`
   - **101 passed in 25.46s**.
3. Full backend suite:
   - `uv run pytest`
   - **341 collected; 341 passed in 68.85s** (final run; an earlier full run also passed in 117.13s).
4. Tracked-file whitespace check from `D:\Projects\AgentOS`:
   - `git diff --check -- backend/agentos/migrations.py backend/agentos/services.py backend/agentos/llm/generator.py backend/agentos/llm/providers.py backend/agentos/llm/reasoner.py backend/agentos/orchestration/planner.py backend/agentos/orchestration/reasoning.py backend/agentos/orchestration/executor.py backend/scripts/benchmark.py backend/scripts/live_check.py`
   - **No whitespace errors** (only repository line-ending normalization warnings).

No live provider, live benchmark or external-service test was run.

### Limitations and W03 hand-off

- **W02 status: TESTED, not VERIFIED.** All local fake-interpreter/provider, migration, API and regression tests pass; live model extraction quality is not established.
- Provenance checks prevent unsupported key values and excerpts, but cannot prove every paraphrased intent, constraint or relative-time normalization is semantically correct.
- Timezone-aware date-times are mandatory. IANA names are checked with ZoneInfo where host data exists; a bounded syntax fallback keeps valid names usable on Windows hosts without IANA data. Malformed names are still rejected.
- Direct scripted PlanningService tests may omit an interpreter for backward compatibility. The production default AppServices path and live scripts always use the real interpreter.
- **W03:** GoalInterpretation is now available on RunView, PlanRequest and ReasoningRequest, and persisted as JSON. Production ToolSpec.returns and integration result payloads were not changed; their structured schemas and validation remain W03 scope.


## W03 - Tool Output Validation

### Original status and missing functionality

**Original status: PARTIALLY_IMPLEMENTED.** Tools had typed arguments, human-readable output descriptions and honest connector errors, but actual ToolResult payloads were not schema-validated before success or downstream template use.

### Implementation completed

- Added provider-independent strict Pydantic payload models for all **22 production tools** across Files, Web, Gmail, Calendar, Slack, Discord, GitHub and Memory.
- Preserved existing JSON shapes: list-returning tools use typed RootModel lists; object-returning tools use typed payloads. Aliases such as `from` remain unchanged, and optional fields are not added when absent.
- Every ToolSpec now requires a Pydantic `result_model`; Catalog rejects non-Pydantic models. Public tool metadata additively includes `result_schema` while retaining `returns` and `args_schema`.
- ExecutionEngine validates the ToolResult envelope and payload immediately after registry execution and before success, unverified-result handling, output persistence or downstream templates.
- Valid results retain existing success and verification behavior. Connector-raised ToolError classes, approval gates and read/write retry semantics are unchanged.
- Empty/malformed responses, missing fields, strict type errors, invalid nested items, invalid time ranges and incomplete verified identifiers become permanent `validation` failures with no automatic retry.
- Malformed calls persist tool-call status `malformed`. Existing step and tool-call error JSON additively store `result_validation: malformed` and safe field-location/message details. Step-finished audit events carry the same safe metadata; malformed payloads and connector summaries are not copied there.
- Failed dependents are skipped through the existing executor path. Final reports use recorded statuses and cannot report malformed results as successful or include their payloads.

### Migration and API compatibility

- **No migration was required.** Existing `plan_steps.error_json`, `tool_calls.error_json`, `tool_calls.status` and audit payloads persist the new validation status and metadata. W02's migration 5 remains the latest schema version.
- Tool catalog API serialization adds `result_schema` for each tool; existing fields and planner descriptions remain compatible.
- Step error objects gain optional validation metadata only for malformed results. Existing run/step result shapes and normal error objects are unchanged.
- No frontend, installer, release, Linux, branding or P1/P2 files were modified by W03.

### Files modified by W03

New files:

- `backend/agentos/tools/results.py` - all result models, envelope checks, safe validation errors and normalization.
- `backend/tests/test_tool_results.py` - 43 schema, connector and executor regression tests.

Modified files:

- `backend/agentos/catalog.py` - required result models, registry invariant and additive public schemas.
- `backend/agentos/orchestration/executor.py` - single production validation boundary, malformed status and safe error persistence.
- `backend/tests/test_executor.py` - schema-valid fake outputs while retaining execution assertions.
- `backend/tests/test_api_execution.py` - complete Discord fake output fields.
- `backend/tests/test_tools_github.py` - realistic timestamp/URL fixtures.
- `PROJECT_CONTEXT/PARTIAL_FEATURES_COMPLETION_TRACKER.md` - additive W03 evidence.

No production connector implementation was replaced or mocked. W01/W02 behavior and unrelated frontend changes were preserved.

### Tests added and commands/results

Forty-three new pytest items cover registry-wide schema presence and representative valid results for every tool; actual valid outputs from all seven connector families; malformed envelopes, empty/missing/wrong-type and nested results; safe validation metadata/audit persistence; no transient retry; normal ToolError distinction; approval/unverified behavior; malformed downstream prevention; and final-report false-success prevention.

Run from `D:/Projects/AgentOS/backend`:

1. Existing executor/API/retry compatibility after schema enforcement:
   - `uv run pytest tests/test_executor.py tests/test_api_execution.py tests/test_step_retry.py -q`
   - **51 passed in 52.28s**.
2. W03-only suite:
   - `uv run pytest tests/test_tool_results.py -q`
   - **43 passed in 16.78s**.
3. Combined W01-W03 focused suite:
   - `uv run pytest tests/test_tool_results.py tests/test_executor.py tests/test_workers.py tests/test_goal_interpretation.py tests/test_api_execution.py tests/test_plan_validation.py -q`
   - **135 passed in 63.15s**.
4. Full backend suite:
   - `uv run pytest`
   - **384 collected; 384 passed in 12.02s**.
5. Tracked-file whitespace check from `D:/Projects/AgentOS`:
   - `git diff --check -- backend/agentos/catalog.py backend/agentos/orchestration/executor.py backend/tests/test_api_execution.py backend/tests/test_executor.py`
   - **No whitespace errors** (only repository line-ending normalization warnings).

No live connector, live provider, benchmark or external-service test was run.

### Limitations and W04 integration notes

- **W03 status: TESTED, not VERIFIED.** All local mocked-transport connector, unit, integration and full regression tests pass; live provider payload reliability is not established.
- Schemas establish structure, types, selected chronology rules and required verified identifiers, not semantic truth or proof of an external side effect. Existing connector verification remains authoritative for read-back checks.
- Enforcement is intentionally at the production executor boundary. Direct out-of-engine connector calls are not intercepted; connector tests explicitly pass their actual outputs through the same validator.
- Empty search/list results remain valid normal outcomes. Empty fetched page text and incomplete required objects are invalid. Unverified action identifiers may be empty when the connector honestly could not confirm an action, but verified success requires them.
- **W04:** permanent `validation` failures now expose safe `result_validation` and field-location details in step errors/audit. A future bounded repair/replanning policy can consume those details without access to malformed payloads. No replanning or new retry loop was added in W03.


## W04 - Automatic Replanning and Self-Correction

### Original status and missing functionality

**Original status: NOT_STARTED.** Bounded transient retry, manual read retry and honest failure reporting existed, but permanent failures could not produce a validated replacement branch or persistent recovery history.

### Implementation completed

- Added a provider-independent Replanner/ReplanRequest contract and production LangChainReplanner through the existing selected provider factory. Production AppServices and live entry points wire it; scripted engines can explicitly inject fakes.
- The existing ExecutionEngine coordinator owns recovery. One special future atomically pauses normal dispatch while a replacement is proposed; no second execution engine was introduced.
- Conservative eligibility is limited to permanent failed repeatable reads with `failed`, `not_found` or `validation` errors and a safe unexecuted affected branch. Writes/actions, open approvals, cancelled/rejected/expired work, uncertain outcomes and replacement-step failures are not automatically replanned.
- Requests contain the bounded goal/interpretation, current validated plan, completed-step output previews, failed-step safe error metadata, catalog and explicit key/dependency constraints. Tool output is marked as data.
- Default limit is **one replan attempt per run**, at most four replacements and twelve total plan/history steps. Stable unused step keys are allocated before the request; malformed, duplicate, cyclic, unknown, over-risk, unauthorized and bad-dependency drafts are rejected and exhausted honestly.
- The entire combined graph is revalidated for keys, dependencies/templates, roles, tool ownership, typed arguments and current policy/risk before an atomic apply transaction.
- Accepted recovery preserves successful steps and outputs, appends pending replacements and marks failed/skipped originals with `superseded_by`. Failed originals remain visible as history and are never rewritten as successes.
- New high-impact replacements use new pending steps and native exact-payload approvals. Old approval IDs/hashes cannot authorize replacement actions; successful or uncertain side effects are never repeated.
- Cancellation prevents application/execution of replacements. Restart resumes accepted pending work or the same persisted running attempt without duplicating actions. Unexpected coordinator aborts close open replan records as failed/exhausted.
- Final status is computed from the active graph. Recovered goals can succeed while reports separately retain superseded failures, replacement history and honest exhaustion/partial completion.
- Safe audits include `replan.created`, `replan.validated`, `replan.completed`, `replan.validation_failed`, `replan.failed`, `replan.exhausted`, `replan.cancelled` and `replan.resumed`. Payloads contain keys/status/rationale metadata, not full model plans or completed content.

### Migration and API impact

- Added **migration 6**, tested with a real on-disk v5 database:
  - New `replans` table with attempt number, trigger, status, safe reason/error, affected/allowed/replacement keys, timestamps and exhaustion timestamp.
  - Nullable `plan_steps.replan_id` for replacement provenance.
  - Nullable `plan_steps.superseded_by` for retained original history.
- Existing runs/steps migrate in place with NULL recovery metadata. The original v4-to-v5 migration test remains pinned to its v5 assertion, while W04 separately tests v5-to-v6.
- Run API serialization additively includes `replans`; step serialization additively includes `replan_id` and `superseded_by`.
- Final reports add `superseded_counts`, `superseded` and `replans`. Existing fields remain, and pre-W04 headline wording is preserved when no recovery history exists.
- No frontend files were modified by W04.

### Files modified by W04

New files:

- `backend/agentos/orchestration/replanning.py` - provider-independent request/result contracts and persistent ReplanView.
- `backend/agentos/llm/replanner.py` - bounded production replanner and prompts.
- `backend/tests/test_replanning.py` - 17 focused recovery and migration tests.

Modified files:

- `backend/agentos/orchestration/executor.py` - eligibility, coordinator pause, persistent attempts, validation/apply, outcomes, cancellation/restart and active scheduling.
- `backend/agentos/orchestration/planner.py` - additive replan/step models and loading/serialization.
- `backend/agentos/orchestration/report.py` - active-graph final status plus superseded/replan history.
- `backend/agentos/migrations.py` - migration 6.
- `backend/agentos/llm/providers.py` - selected-provider replanner factory.
- `backend/agentos/llm/generator.py` - shared catalog prompt formatter.
- `backend/agentos/services.py` - production AppServices wiring.
- `backend/scripts/benchmark.py` and `backend/scripts/live_check.py` - live entry-point wiring; neither was run.
- `backend/tests/test_executor.py` - optional scripted replanner injection.
- `backend/tests/test_goal_interpretation.py` - pin the original migration test to v5 while W04 tests v6 separately.
- `PROJECT_CONTEXT/PARTIAL_FEATURES_COMPLETION_TRACKER.md` - additive W04 evidence.

No replanning was added to UI, installer, release, Linux, branding or P1/P2 scope. W01-W03 and unrelated work were preserved.

### Tests added and commands/results

Seventeen new pytest items cover eligible unknown-channel recovery, successful work preservation, active dependency/template correctness, fresh exact-payload approval and old-hash rejection, no duplicate side effect, repeated failure/attempt exhaustion, malformed/cyclic/unauthorized/over-risk/unknown-dependency/empty replans, partial completion, cancellation during generation, accepted and running restart recovery, real v5-to-v6 migration, production provider prompts, uncertain side-effect exclusion and permission-failure exclusion.

Run from `D:/Projects/AgentOS/backend`:

1. Existing execution/API compatibility:
   - `uv run pytest tests/test_executor.py tests/test_step_retry.py tests/test_api_runs.py -q`
   - **52 passed in 6.34s**.
2. W04-only suite:
   - `uv run pytest tests/test_replanning.py -q`
   - **17 passed in 1.32s**.
3. Combined W01-W04 focused suite:
   - `uv run pytest tests/test_replanning.py tests/test_executor.py tests/test_step_retry.py tests/test_goal_interpretation.py tests/test_tool_results.py tests/test_api_runs.py tests/test_providers.py -q`
   - **139 passed in 6.31s**.
4. Full backend suite:
   - `uv run pytest`
   - **401 collected; 401 passed in 36.57s** (final run after abort-accounting review; an earlier full run passed in 12.37s).
5. Tracked-file whitespace check from `D:/Projects/AgentOS`:
   - `git diff --check -- backend/agentos/migrations.py backend/agentos/services.py backend/agentos/llm/generator.py backend/agentos/llm/providers.py backend/agentos/orchestration/planner.py backend/agentos/orchestration/executor.py backend/agentos/orchestration/report.py backend/scripts/live_check.py backend/tests/test_executor.py backend/tests/test_goal_interpretation.py`
   - **No whitespace errors** (only repository line-ending normalization warnings).

No live replanner, live provider, benchmark or external-service test was run.

### Limitations and W05 integration notes

- **W04 status: TESTED, not VERIFIED.** Local fake-replanner/provider, execution, approval, cancellation, restart, migration and full regression tests pass; live recovery quality is not established.
- Recovery is intentionally limited to safe failed read branches. It does not repair planning-stage failures, clarification loops, uncertain actions or repeated replacement failures.
- One attempt is the default, not an unbounded iterative agent loop. Four replacements and the twelve-step total bound constrain recovery scope.
- Output previews are bounded and may omit information needed for a complex recovery; an unusable proposal fails honestly instead of receiving unlimited repair attempts.
- Validation establishes graph/governance safety, not whether a proposed alternative is semantically best.
- **W05:** persistent attempt counts, exhaustion timestamps, safe errors, `max_replans`, replacement/total-step bounds and preview caps are concrete hooks for future time/tool/token budgets. No global execution, connector-call or token budget was implemented in W04.


## W05-A - Execution Budgets and Reliability (first half)

### Scope and status

**W05-A status: TESTED, not VERIFIED. Overall W05 remains PARTIALLY_IMPLEMENTED.** This half adds durable budgets, actual resource accounting, admission and deadline safety. W05-B idempotency, side-effect lost-response recovery, expanded manual retry and approval request-again remain explicitly unimplemented.

### Implementation completed

- Added configurable defaults: **600 seconds active execution**, **30 actual tool invocations**, **100,000 reported total tokens**, and **3 concurrent active runs**. A null token budget disables only that budget.
- Added one shared ResourceLedger used by interpretation, planning, specialized workers, replanning and tool execution. Limits are snapshotted per new run; Settings changes affect new runs and the global admission cap without rewriting existing run limits.
- Persisted active execution time, actual tool-call reservations, LLM call count, input/output/total tokens where reported, usage availability, replan count, active/queue timestamps and durable `limit_exceeded:<limit>` reason.
- Token usage comes only from raw provider metadata (Gemini/OpenAI/Ollama shapes). Structured calls preserve raw responses. Missing usage leaves token fields NULL and `token_usage_available` false; no estimates or zero-valued fabrication are used.
- Token checks occur after actual provider responses and before further planning/work. Tool reservations occur atomically immediately before real connector invocations, including retries, never at plan/approval creation. An excess invocation is not started.
- Active time pauses for approval waits, terminal states and shutdown, resumes on execution/restart/manual read retry, and reloads from durable accounting.
- Added database-backed concurrent admission with a `QUEUED` state. Running/retrying/approval-waiting runs consume slots; terminal and queued runs do not. Oldest queued work is admitted when capacity is released or increased, and queued cancellation is safe.
- Added cooperative per-step deadlines around tool, worker and replanner calls using the remaining active-time budget. Late results are ignored and dependents/new work are stopped.
- Python threads cannot be forcibly killed. Timed-out reads fail with `limit_exceeded:active_time`; timed-out writes fail as `verification_failed` with `uncertain: true` and the durable limit reason, never as safely cancelled and never automatically retried/replanned.
- Durable limit outcomes prevent further dispatch and cannot produce SUCCEEDED. Reports include actual resources and limit reason. Admission moves outside the coordinator lock, avoiding nested synchronous-drive deadlock.
- Added resource usage/active/limit/admission audit events without message content or secrets.

### Migration and API/settings impact

- Added **migration 7**, tested with a real on-disk v6 database. Existing runs receive the defaults above, zero counters, NULL token measurements and NULL limit/activity timestamps.
- Run API additively includes `resources` (limits, usage, availability, activity/queue timestamps and reason) and `limit_reason`; final reports include the same resource outcome.
- Added additive `QUEUED` run status and transitions. Existing fields/statuses remain unchanged.
- Settings serialization adds `resources`; Admin-only `POST /api/settings/resources` validates and saves execution budgets. No secret values are included.
- No frontend files were modified by W05-A.

### Files modified by W05-A

New files:

- `backend/agentos/orchestration/resources.py` - settings, token metadata parsing, resource view and shared ResourceLedger.
- `backend/tests/test_resources.py` - 14 focused budget/admission/migration tests.

Modified files:

- `backend/agentos/migrations.py` - migration 7.
- `backend/agentos/orchestration/states.py` - queued admission state.
- `backend/agentos/orchestration/planner.py` - per-run limits, planning usage checks and resource serialization.
- `backend/agentos/orchestration/goal.py`, `reasoning.py`, `replanning.py` - run identity for usage accounting.
- `backend/agentos/orchestration/executor.py` - admission, active-time accounting, reservations, deadlines and limit outcomes.
- `backend/agentos/orchestration/report.py` - resource/limit reporting.
- `backend/agentos/services.py` - shared ledger, defaults and runtime settings application.
- `backend/agentos/settings_store.py` and `api_settings.py` - persisted validated resource settings and additive API.
- `backend/agentos/llm/providers.py`, `generator.py`, `reasoner.py`, `interpreter.py`, `replanner.py` - actual raw usage capture through one recorder.
- `backend/scripts/benchmark.py` and `backend/scripts/live_check.py` - production entry-point accounting; neither was run.
- `backend/tests/test_goal_interpretation.py` and `test_replanning.py` - raw-response fake compatibility and original migration-version pins.
- `PROJECT_CONTEXT/PARTIAL_FEATURES_COMPLETION_TRACKER.md` - additive W05-A evidence.

No W05-B idempotency/recovery, UI, installer, release, Linux, branding or P1/P2 work was implemented. W01-W04 and unrelated work were preserved.

### Tests added and commands/results

Fourteen new pytest items cover tool-call cutoff before an excess call, read/write active-time timeouts, uncertain write semantics, planning/worker/replanner usage, token-present and token-absent behavior, concurrent cap/release, queued cancellation, checkpoint enforcement, active-time persistence/reload and approval-wait exclusion, real v6-to-v7 migration, additive Admin settings and provider metadata shapes.

Run from `D:/Projects/AgentOS/backend`:

1. Existing planning/execution/recovery regression suite:
   - `uv run pytest tests/test_executor.py tests/test_planner.py tests/test_workers.py tests/test_goal_interpretation.py tests/test_replanning.py -q`
   - **97 passed in 11.80s**.
2. W05-A-only suite:
   - `uv run pytest tests/test_resources.py -q`
   - **14 passed in 5.93s**.
3. Combined focused suite:
   - `uv run pytest tests/test_resources.py tests/test_executor.py tests/test_step_retry.py tests/test_replanning.py tests/test_goal_interpretation.py tests/test_tool_results.py tests/test_api_settings.py -q`
   - **148 passed in 18.00s**.
4. Retry/resource check after final review:
   - `uv run pytest tests/test_step_retry.py tests/test_resources.py -q`
   - **20 passed in 6.54s**.
5. Full backend suite:
   - `uv run pytest`
   - **415 collected; 415 passed in 16.81s** (final preserved-tree run; earlier full runs passed in 60.18s and 17.27s).
6. Tracked-file whitespace check from `D:/Projects/AgentOS`:
   - `git diff --check -- backend/agentos/migrations.py backend/agentos/services.py backend/agentos/settings_store.py backend/agentos/api_settings.py backend/agentos/llm/generator.py backend/agentos/llm/providers.py backend/agentos/llm/reasoner.py backend/agentos/orchestration/planner.py backend/agentos/orchestration/executor.py backend/agentos/orchestration/report.py backend/agentos/orchestration/states.py backend/scripts/live_check.py backend/tests/test_goal_interpretation.py backend/tests/test_replanning.py`
   - **No whitespace errors** (only repository line-ending normalization warnings).

No live provider, live connector, benchmark or external-service test was run.

### Limitations and W05-B hand-off

- Deadline enforcement is cooperative. A sync handler/provider thread may continue in the background after its result is abandoned; connector deadlines remain necessary. The system never claims that thread was forcibly stopped.
- Token enforcement is limited to providers that return usage. Partial/null fields remain explicit; unavailable usage cannot enforce a token ceiling.
- Active-run admission coordinates one local backend/database. Multi-process distributed admission is not provided.
- Active-time uses wall-clock accounting and cooperative checkpoints, not CPU time or hard preemption.
- W05-A is fully covered by the local automated suite; live provider metadata and long-running connector behavior are not VERIFIED.
- **W05-B remaining:** general idempotency, side-effect lost-response recovery, expanded manual retry and expired-approval request-again. The durable reservations, actual counts, uncertain timeout metadata and limit reasons are the accounting hooks for that work; none of those behaviors was added here.

## W05-B - Idempotency and Safe Recovery (second half)

### Scope and status

**W05-B status: TESTED, not VERIFIED. Overall W05 status: TESTED** (W05-A and W05-B implemented; full backend suite green). No live connector was called; provider-native idempotency behaviour is implemented against documented APIs and exercised only with fake transports.

### Implementation completed

- **Durable action-attempt ledger** (`orchestration/idempotency.py`, migration 8 `action_attempts`). Every approved action gets an idempotency key = SHA-256(run, step, approved payload hash), independent of which approval ID authorized it. An attempt row is written immediately before the connector call and finished as `succeeded`, `failed` (provably not sent: `maybe_sent=False`), `uncertain` (lost response, timeout, unverified or malformed answer) or `recovered`. `detail_json` stores only validated output identifiers and a short note, never bodies or secrets.
- **Before any approved action runs again for the same key** the executor (`_settle_earlier_attempt`):
  - reuses a recorded success without calling the connector (`action.deduplicated`);
  - for `started`/`uncertain`, runs the tool's read-only recovery check; if the effect is proven present the step succeeds as recovered (`action.recovered`), otherwise the attempt stays `uncertain` and the step fails with `verification_failed` + `uncertain: true` and is **not executed** (`action.uncertain`). Editing the payload (new hash) is the only way to send something anyway.
- **Provider-native idempotency where available:** Discord `nonce` + `enforce_nonce`; Calendar deterministic event `id` (`agentos<key>`) with HTTP 409 mapped to `conflict` and the existing event reused; Gmail deterministic `Message-ID` header. **Read-back recovery checks** (`ToolRegistry.register_recovery`, never act): Gmail `rfc822msgid:` search in Sent, Calendar event by ID, Slack bot post with identical text since the attempt began, Discord bot post with identical text/nonce in recent messages, GitHub issue with identical title by the signed-in account since the attempt began, files move (destination present, source gone) and delete (file gone).
- **Restart:** `resume_interrupted` marks attempts left `started` as `uncertain` (`action.interrupted`); they are never marked failed and never re-executed automatically.
- **Expanded manual retry** (`retry_step`): reads unchanged (reconnectable `not_connected`/`transient` only). Failed actions may now be retried after `not_connected`, `transient`, `verification_failed`, `interrupted` or `limit_exceeded:active_time`, only by the owner or an Admin, only when the connector is ready. All pending/approved approvals for the step are invalidated (`ApprovalService.retire_step`, audit `approval.invalidated`), so an old approval ID or hash can never authorize the retry; the step re-requests a **fresh exact-payload approval** and the idempotency check runs before any execution.
- **Request-again for expired approvals** (`ExecutionEngine.request_again`, `POST /api/approvals/{id}/request-again`): owner/Admin only; only for an `expired` request whose step is `expired`, not superseded, run not cancelled and payload intact; once per request. Creates a new approval ID and expiry with the identical payload, records `reissued_from` (migration 8 column) and `approval.reissued`; approving still requires the existing native confirmation through the decision channel.
- Run API additively returns `action_attempts` (IDs, tool, status, approval ID, external reference, times). Approval API additively returns `reissued_from`.
- W05-A budgets, timeouts, output validation and audit integrity are preserved: deadline expiry during an action finishes its attempt as `uncertain`; malformed answers are `uncertain` (the app answered) and still fail validation without propagation.

### Files modified by W05-B

- `backend/agentos/migrations.py` (migration 8), `backend/agentos/orchestration/idempotency.py` (new), `backend/agentos/orchestration/executor.py`, `backend/agentos/orchestration/approvals.py`, `backend/agentos/api.py`, `backend/agentos/tools/base.py`, `backend/agentos/tools/setup.py`, `backend/agentos/tools/google.py`, `backend/agentos/tools/discord.py`, `backend/agentos/tools/slack.py`, `backend/agentos/tools/github.py`, `backend/agentos/tools/files.py`.
- Tests: `backend/tests/test_idempotency.py` (new, 14 tests); `backend/tests/test_resources.py` (v6 migration test now asserts the latest version `len(MIGRATIONS)` instead of the hard-coded 7); `backend/tests/test_step_retry.py` (the refused-action case now uses a non-retryable `validation` failure, because reconnectable action retry is now allowed through a fresh approval and is covered by the new tests).

### Tests added and commands/results

Fourteen tests cover: lost response recorded as uncertain (no false success); retry after lost response recovers without a second post and invalidates the old approval; unconfirmable earlier attempt never repeated; definite failure retried through a fresh approval; recorded success reused on duplicate execution; ownership enforcement; restart marks interrupted attempts uncertain; request-again (new ID, same hash, lineage, once only, Member refused, native confirmation still required); only expired requests can be asked again; real v7-to-v8 on-disk migration; Discord nonce; Calendar fixed ID + 409 reuse + recovery; Gmail Message-ID + recovery; file recovery checks.

Run from `D:/Projects/AgentOS/backend`:

1. `uv run pytest -q tests/test_idempotency.py` - **14 passed** (after correcting one assertion in the new test that compared an URL-encoded query string).
2. `uv run pytest -q` - **429 passed in 20.09s** (baseline 415 + 14).

No live provider, connector or benchmark run.

### Limitations

- Provider-native idempotency (Discord nonce window, Gmail honouring a client Message-ID, Calendar client event IDs) follows documented behaviour but is **not VERIFIED** against live services.
- Slack and GitHub have no native idempotency; recovery relies on finding identical text/title since the attempt began. A human posting identical text in that window could be mistaken for the earlier attempt (it would then be reported as recovered, not re-sent).
- Write-tier actions that run without approval (e.g. `files.move`, `gmail.draft`) are not keyed on their first run; they enter the ledger when retried, because a retried action always goes through an approval.
- If an earlier attempt cannot be confirmed either way, the action stays blocked for that payload by design; the user must check the app and edit the action to send it anyway.

## W06 - Automatic Memory and Adaptation (in progress)

### Status

**W06 status: PARTIALLY_IMPLEMENTED.** Three sub-features are implemented and covered by tests; the rest of W06 is not started. W06 must not be marked TESTED until all listed items exist.

### Implemented in this pass

- **Secret exclusion** (`backend/agentos/secret_scan.py`, new): free-text detection of private keys, API keys/tokens (OpenAI-style, Google, Slack, GitHub, Tavily, AWS, JWT, Discord bot, bearer) and `password=`/`token=`-style assignments. `MemoryStore._checked` refuses any create/update containing one (API 422, memory tool `validation`), so secrets never reach `memory_items` or vectors. Only the kind is reported, never the value. `redact_secrets` is used for generated summaries.
- **Automatic Episode memory**: `ExecutionEngine._remember_episode` writes one Episode per SUCCEEDED/PARTIALLY_SUCCEEDED run for its owner (source `episode:<run_id>`, de-duplicated): date, redacted goal (max 200 chars), outcome, step counts and action tool/status names only. Never outputs, bodies or secrets. Failures are logged and never affect the run. Audit `memory.episode_created` (item ID only).
- **Recommendation dismiss/snooze** (migration 9 `recommendation_states`, keyed by profile and a hash of the normalised goal, so goal text is not copied): `POST /api/recommendations/{goal_key}/dismiss` and `/snooze` (`days` 1-30), own profile only, audited with the hash only. `GET /api/recommendations` additively returns `goal_key` and hides dismissed and currently snoozed goals.

### Files modified

`backend/agentos/secret_scan.py` (new), `backend/agentos/memory_store.py`, `backend/agentos/orchestration/executor.py`, `backend/agentos/adaptation.py`, `backend/agentos/api_activity.py`, `backend/agentos/migrations.py` (migration 9), `backend/tests/test_memory_lifecycle.py` (new, 6 tests), `backend/tests/test_idempotency.py` (v7->v8 test pinned to exactly migration 8).

### Tests and results

From `D:/Projects/AgentOS/backend`: `uv run pytest -q` - **435 passed in 17.77s** (415 baseline + 14 W05-B + 6 W06). New tests: secret detection/redaction, secret refusal via API and agent tool with nothing stored, bounded de-duplicated Episode without secrets, dismissed recommendation stays hidden, snooze hidden only for that profile and bounded days, real v8-to-v9 migration.

### Remaining W06 work (not started)

Suggested memories with Confirm/Dismiss; similarity-based de-duplication; memory update history and restoration; persisted per-run recall/usage provenance (today only the `memory.recalled` audit event exists); structured team information; semantic recurring-goal detection (recommendations still use normalised exact matches); reuse of successful historical plans. Frontend controls for dismiss/snooze are not added yet (W08).

## W06 - Automatic Memory and Adaptation (completed)

### Status

**W06 status: TESTED, not VERIFIED.** All W06 backend items are implemented and covered by automated tests; the full backend suite is green. Live recall quality with the real embedding model and a live LLM was not measured. Desktop UI for these features is W08 scope (the renderer IPC allowlist does not yet expose the new routes).

### Implemented (in addition to the earlier W06 pass: secret refusal, automatic Episode memory, recommendation dismiss/snooze)

- **Suggested memories.** `memory.save` called by an agent now creates a `suggested` item (migration 10 `memory_items.status`). Only `active` items are searched (`memory.search` tool, API search) and recalled into planning. `POST /api/memory/{id}/confirm` and `/dismiss` (own profile only; Auditors refused; audited by ID only). `GET /api/memory` additively returns `suggestions`.
- **Similarity de-duplication** (`MemoryStore.find_similar`, `agentos/similarity.py`): same text ignoring case/spacing, cosine ≥ 0.92 with the local embedding model, or keyword Jaccard ≥ 0.85 (≥ 3 keywords) without it; considers active and suggested items of the same profile and type only. API returns 409; the agent tool returns the existing item. Secret-looking text is never embedded or compared.
- **Version history and restore** (`memory_versions`): every edit stores the previous type/text; `GET /api/memory/{id}/history`, `POST /api/memory/{id}/restore/{version_id}` (restoring records the replaced text, so it can be undone; restored text is re-validated including secret refusal). Forgetting an item deletes its history (trigger `memory_versions_forget`) as well as its vector.
- **Usage provenance** (`memory_usage`): planning records the saved items it recalled per run. `GET /api/memory/{id}/usage` (runs that used an item) and `GET /api/runs/{run_id}/memory` (items a run used; Admins/Auditors reviewing another profile's run get IDs and types only, never the text). Audit `memory.recalled` now also carries each item's kind.
- **Structured team directory** (`agentos/team.py`, `team_members`): name, role, email (single address), handle, time zone, reports-to; per profile; validation, secret refusal, no self-reporting or reporting loops; deleting a manager clears their reports' link. Routes `GET/POST /api/team`, `POST/DELETE /api/team/{id}`. Planning recalls the members a goal mentions (full name, first name or handle) as `team:` items with email, handle, time zone and manager.
- **Semantic recurring goals**: recommendations group a profile's last 100 goals by meaning (cosine ≥ 0.85 with the local model) or words (Jaccard ≥ 0.6 without it) instead of exact text; `matched_by` reports which. A dismissal or snooze of any wording hides the whole group.
- **Reuse of successful plans** (`adaptation.similar_successful_plan`): planning receives the outline (step keys, tools, titles; never outputs) of the most recent SUCCEEDED run of the same profile with a similar goal, labelled in the prompt as a structure to reuse if it fits. No saved-template feature was added.
- Prompt origin labels for recalled items: user-written, agent-saved, team directory, earlier plan, episode, feedback.
- Time zone validation uses the IANA zone list where available and a strict IANA-format check on Windows, which has no zone database without the `tzdata` package (no new dependency added).

### Migration

Migration 10: `memory_items.status` (default `active`, so existing items keep working), `memory_versions`, `memory_usage`, `team_members`, trigger `memory_versions_forget`. Real on-disk v9 -> v10 test.

### Files

New: `backend/agentos/similarity.py`, `backend/agentos/team.py`, `backend/tests/test_w06_memory.py` (13 tests). Modified: `backend/agentos/migrations.py`, `memory_store.py`, `tools/memory.py`, `adaptation.py`, `services.py`, `api_memory.py`, `orchestration/planner.py`, `llm/generator.py`; tests `test_tools_memory.py` (agent saves are confirmed before searching; one new assertion that an unconfirmed suggestion is not searchable), `test_memory_lifecycle.py` (v8->v9 test pinned to `MIGRATIONS[:9]`), `test_tool_results.py` (unpacks the 4-value helper).

### Tests and results

From `D:/Projects/AgentOS/backend`: `uv run pytest -q` - **448 passed in 42.77s** (435 before W06 completion + 13). The new tests cover suggestion lifecycle and recall exclusion, owner/Auditor enforcement, de-duplication by words and by meaning, cross-profile non-comparison, history/restore/undo and history deletion, usage provenance both ways with non-owner redaction, team validation/loops/manager deletion/isolation, team recall into planning, recurring goals by words and by meaning, group-wide dismissal, successful-plan reuse (failed runs excluded) and the real v9->v10 migration.

### Limitations

- Similarity thresholds (0.92 de-dup, 0.85 goals, 0.6/0.85 keyword) are chosen, not tuned on real data; retrieval quality is not measured.
- Recurring-goal grouping is greedy against each group's newest wording and scans the last 100 runs per request.
- Team mention matching is by name or handle as a whole word; two members with the same first name are both recalled.
- No UI yet for suggestions, history, usage, team or the new recommendation fields (W08).

## W07 - Privacy and Security Completion (completed)

### Status

**W07 status: TESTED, not VERIFIED.** Every W07 task is implemented in the backend and covered by automated tests; the full backend suite is green. No live connector, live LLM or desktop UI evidence was gathered. Buttons for deleting runs/profiles and viewing policy history are W08 scope (the renderer IPC allowlist does not yet expose the new routes).

### Implemented

- **Audit minimisation** (`agentos/privacy.py`). Free text in audit events is replaced by an 80-character, secret-redacted excerpt plus its length and SHA-256 fingerprint: `run.created` goal, `clarification.requested`/`clarification.answered` question and answer, `policy.financial_blocked`. `approval.requested` arguments keep short values (channel, recipient, IDs) and reduce longer text (message bodies) to excerpt/length/fingerprint; the exact payload remains in the approvals table and bound by `payload_hash`. `step.finished` summary/verification/error message, `step.retrying` error and `run.finished` headline are bounded to 160 characters.
- **Free-text secret redaction.** `AuditLog.append` now masks secret-looking text in every string value (not only sensitive key names). `secret_scan` adds Stripe keys, Slack and Discord webhooks, credentials in URLs, "password is ..." phrasing and payment card numbers (issuer prefix + Luhn check, so Slack timestamps and ordinary numbers are not redacted). The same detection already guards memory, team entries and Episode summaries.
- **Deterministic financial blocking** (`governance.financial_action`). A goal or clarification answer that directly instructs a payment, transfer, purchase or trade is refused (HTTP 403 `policy_denied`) before any model sees it, with an audited `policy.financial_blocked` event. Matching is on the instruction at a sentence/clause start, so mentions ("email Alex asking them to pay the invoice", "send a payment reminder") are allowed. AgentOS still has no payment tools.
- **Run deletion** `DELETE /api/runs/{run_id}` (owner only; 409 while CREATED/PLANNING/QUEUED/RUNNING/WAITING_FOR_APPROVAL/RETRYING). Removes plan steps, approvals, tool calls, replans, action attempts, memory usage, and memory derived from the run (Episode, rating, unconfirmed suggestions). Items the person confirmed are kept. Audit `run.deleted` carries row counts only.
- **Profile deletion** `DELETE /api/profiles/{id}` (Admin only, body `{"confirm_name": <exact display name>}`). Removes the profile's runs (as above), memory (vectors and versions through triggers), memory usage, recommendation states and team directory. Refuses the last Admin and a profile with a run in progress. Approvals the profile decided on other profiles' runs keep their record with `decided_by` cleared. No other profile's data is touched. Audit `profile.deleted` carries role and counts.
- **Versioned governance policy** (migration 11 `policy_versions`, append-only by trigger). Every save records a version with `changed_by`; the existing policy becomes version 1. `GET /api/settings/policy/history` (all roles), `POST /api/settings/policy/restore/{version}` (Admin; re-validated against today's catalog, so a restore can never lower a tier; recorded as a new version with `restored_from`). Settings now report the current `policy.version`.
- **Authorization review.** A test drives 22 run, approval, memory, team, profile and policy routes as another Member and asserts a 4xx with nothing changed; integration connect/disconnect is Admin-only for Members and Auditors; Auditors can review but not submit, delete, change policy or write memory.
- **Prompt-injection tests** for email (`gmail.read`), Slack, Discord and web (`web.fetch`) content: injected instructions reach the worker only inside its untrusted inputs, cannot add steps or call other tools, and even a model that obeys the injection only produces a post that waits for approval of its exact payload; rejecting it sends nothing.
- **Malformed input**: 26 malformed requests (wrong types, oversized, invalid JSON, bad path/query parameters, unknown routes) all return a 4xx `{ok: false}` envelope, never a 500 or traceback.
- **On-disk interrupted-process recovery**: a real database file left with a run in PLANNING and an action attempt `started` is reopened through the app start-up; the run is FAILED, the attempt becomes `uncertain` (never repeated), and the audit chain verifies.

### Migration

Migration 11: `policy_versions` + append-only triggers, seeded from the saved policy. Real on-disk v10 -> v11 test.

### Files

New: `backend/agentos/privacy.py`, `backend/tests/test_w07_privacy.py` (73 tests), `backend/tests/test_w07_injection.py` (13 tests). Modified: `backend/agentos/audit.py`, `secret_scan.py`, `governance.py`, `migrations.py`, `settings_store.py`, `api.py`, `api_settings.py`, `orchestration/planner.py`, `orchestration/approvals.py`, `orchestration/executor.py`.

### Tests and results

From `D:/Projects/AgentOS/backend`: `uv run pytest -q` - **534 passed in 35.44s** (448 after W06 + 86 W07: 73 privacy/security, 13 prompt-injection).

### Limitations

- Audit events written before this change still hold full goals and arguments; they cannot be edited without breaking the hash chain. Deleting a run removes its private rows but not those older audit payloads.
- Financial blocking is pattern-based on English instructions; unusual phrasing or other languages can pass. There are still no payment tools, and every outbound action needs exact approval.
- Secret detection is pattern-based; secrets with no recognisable shape are not found.
- Profiles separate people sharing one Windows account; they are not a security boundary against someone who controls that account.

## W08 - Desktop UI Completion (completed)

### Status

**W08 status: TESTED, not VERIFIED.** Typecheck, 77 component tests, the production build and the Electron smoke test pass. Nobody has clicked through the new screens interactively, and no accessibility audit with a screen reader was run.

### Implemented

- **Plumbing.** `app/src/main/ipc.ts` allowlist gains exactly the W05-W07 routes (run delete and memory used, request-again, recommendation dismiss/snooze, memory confirm/dismiss/history/usage/restore, team CRUD, policy history/restore, profile delete, resources settings) and bounded audit filter query parameters; approval decisions still go only through the native-confirmation channel. `shared/api.ts` types (QUEUED, replans, resources, limit reason, memory status/versions/usage, team, policy versions, recommendation key) and typed `lib/api.ts` methods. `isAllowed` exported for tests.
- **Already present and kept:** global command bar (Ctrl/Cmd+K, existing tests), approval-notification deep links and highlight.
- **Workspace:** QUEUED explanation (auto-start, still cancellable, polled while queued), limit-reached message per limit, resources panel (usage vs limits; tokens shown as "Not reported by the provider" when absent, never estimated), replan history with replaced/added step markers, "Memory used" panel (content, forgotten or hidden for non-owners), in-app "Delete run" confirmation for owners of non-busy runs.
- **Approval Center:** "Request again" for the owner's expired requests (calls only request-again, never decide; new request highlighted), "Asked again" label; decided table and payload view moved into `ApprovalHistory.tsx` / `ApprovalPayload.tsx` unchanged in behaviour.
- **Audit Logs:** filter bar (event type prefix, actor, outcome, debounced text, Clear) backed by the backend's parameterised filters (`GET /api/audit?event_type&actor&outcome&q`, added in W08 backend work with an injection-safe test); decision tree hidden while filtered.
- **Dashboard:** recommendation Dismiss and Snooze 7 days (hidden for Auditors), grouping shown.
- **Memory:** "Suggested by agents" panel with Confirm/Dismiss (owner only), per-item History with Restore and "Used in" provenance, Team directory with add/edit/remove, reports-to and hierarchy ordering.
- **Settings & Governance:** policy version history with Admin Restore; Admin "Delete profile" with exact-name confirmation and backend error display.
- Accessibility work in all new UI: labelled controls, real buttons with specific accessible names, role=status/alert announcements, focus return after cancel, no colour-only status.

### Environment fix found during W08

`npx vitest run` failed for every test file ("Vitest failed to find the current suite") after Dependabot PR #15 raised jsdom 31.0.1 -> 31.2.0; CI did not catch it because it never ran the frontend unit tests. jsdom is pinned to 31.0.1 (dev dependency, the previously working version) and CI now runs `npm test` after the typecheck.

### Tests and results

From `D:/Projects/AgentOS/app`: `npm run typecheck` clean; `npx vitest run` **11 files, 77 tests passed** (27 before + 50 new: Workspace 12, request-again 6, Memory suggestions/history 10, Team directory 6, Dashboard 4, Audit filters 4, Governance 8); `npm run build` passed; `npm run smoke` (with ELECTRON_RUN_AS_NODE cleared for that process) printed `SMOKE PASS: renderer shows "Backend connected"`.

### Limitations

- Not exercised by a person in the running app; layout of the new tables is unchecked visually.
- Request-again ownership in the UI comes from the newest 100 runs; older expired requests do not show the button.
- Renderer bundle is 828 kB (a Vite size warning that predates W08).

## W09 - Benchmark and Functional Reliability (partially complete)

### Status

**W09 status: PARTIALLY_IMPLEMENTED.** Every code and test task is done and green. The unchanged benchmark was rerun live with a substitute model (below); 11 of 20 cases could not execute because their test accounts are not connected, so the completion and live approval-gate targets are not claimed.

### Benchmark root causes (from the 2026-12-06 run) and fixes

| Cases | Root cause found in current code | Fix |
|---|---|---|
| 2-4 FAILED (find risks.md / launch-plan.md / team.md "in my Atlas notes/files") | The model copied "Atlas notes"/"Atlas files" into `files.search` `folder`; a non-path folder failed validation ("Use a full path"). Case 1 (no folder phrase) passed. Reproduced with the synthetic test data. | A folder given by name is matched to folders of that name inside the allowed scope, otherwise every allowed folder is searched with a note; real paths keep the same scope checks (outside scope still `forbidden`). Planner rule 11 tells the model to omit `folder` unless it has a full path. |
| 11, 14, 18, 20 "unexpected tools" | Over-planning: `web.fetch` after `web.search`, `memory.search` when memory is already recalled, `slack.list_channels` before posting to a named channel, `calendar.freebusy` before an invite at an exact time. | Planner rule 10: fewest tools, with those four cases named. Assertions and dataset unchanged. Effect not measured live (see blocker). |
| 10, 12, 13, 15-17, 19 "connect ..." | Connectors were not connected in the benchmark environment. | Environmental, not a product defect. |
| Median planning 20.8 s | Includes the W02 interpretation call plus the planning call on a free cloud model. | Not changed; cannot be measured now. |

### Reliability tests added (`backend/tests/test_w09_reliability.py`, 32 tests)

- Injected read failures through the real engine: HTTP 429 every time, timeout every time, revoked credentials, malformed output, connector crash. **False successes: 0/5**; retries bounded (≤ 3 calls); downstream steps never succeed on missing data. A 429 that clears is retried once and succeeds; malformed output is not retried.
- Actions whose result cannot be confirmed (verifier mismatch, lost response after send): never reported as done and never repeated (1 call).
- **Approval enforcement: 6/6 high-impact catalog tools (+1 raised by policy) = 100%** never run before exact-payload approval; rejection runs nothing; approval without the native confirmation is refused. A guard test fails if a new high-impact tool is added without being measured.
- Folder-name search regressions, planner rule presence, and the model-check crash.
- Prompt injection (W07, 13 tests) and process interruption on a real file (W07) are part of the same failure-injection set.

### Memory retrieval evaluation (`backend/scripts/memory_eval.py`, synthetic, in-memory)

16 paraphrased questions over 16 synthetic memories, local fastembed model from `D:\dev-cache\fastembed`:

| Mode | hit@1 | hit@3 | MRR | 1,000 items: median / max search |
|---|---:|---:|---:|---|
| Keyword only | 0.812 | 0.938 | 0.875 | 16.5 ms / 20.6 ms |
| Hybrid (local model) | 0.938 | 0.938 | 0.938 | 129.1 ms / 170.1 ms (insert 1,000 with embeddings: 15.8 s) |

Small synthetic set written for this evaluation; indicative only.

### Live benchmark rerun: blocked (environmental)

`uv run python scripts/benchmark.py` (unchanged) on 2026-12-25 returned `llm_unavailable` for all 20 cases in about 0.4 s each. Diagnosis without printing the key: the configured OpenAI-compatible endpoint (api.tokenrouter.com) answers `GET /models` with `{"data": null}` and `POST /chat/completions` with **404 `model_not_found`** for `deepseek/deepseek-v4.1-flash-1017-free` ("does not exist or is not available to this API key"). That run's file is kept outside the repo (session scratchpad); `docs/testing/BENCHMARK.md` keeps the 2026-12-06 baseline. The built-in `--llm-check` crashed on the null model list; fixed and tested.

**Comparison with baseline: none possible.** Baseline remains 20/20 valid plans, 6/20 verified completions, 20.791 s median planning, approval gates unmeasured. Targets (20/20, ≥16/20, ≤8 s, 100 % approval enforcement, 0 false successes) are **not claimed** from a live run; approval enforcement 100 % and 0 false successes are shown only by the controlled engine tests above.

### To finish W09

Choose an available model (Settings > AI model) or restore access for the key, connect the synthetic Google, Slack and web-research test accounts, then run `uv run python scripts/benchmark.py` from `backend/`.

## Final results (2026-12-25)

- Backend: `uv run pytest -q` - **567 passed** (448 after W06; +86 W07; +1 audit filters; +32 W09).
- Frontend: typecheck clean; **77 passed** (11 files); build passed; Electron smoke passed.

### Live benchmark rerun with a substitute model (2026-12-25)

The configured model was unavailable (404) and Codex CLI was at its usage limit, so the unchanged `scripts/benchmark.py` was run with **Claude Sonnet through the local Claude Code CLI**, reached by a temporary OpenAI-compatible bridge on 127.0.0.1. The bridge and wrapper lived in the session scratchpad and are not part of the repository. The CLI ran with no tools, no MCP servers, no project settings and no saved session. Saved AgentOS settings and keys were not changed. The harness changed only the client timeout (180 s) and turned off client retries. Token usage was not reported, so none was recorded.

| Measure | Baseline 2026-12-06 | 2026-12-25 | Target |
|---|---:|---:|---:|
| Valid plans | 20/20 | **20/20** | 20/20 |
| Verified completions | 6/20 | **9/20** | ≥16/20 |
| Unexpected tools | 4 | **0** | — |
| File cases 2-4 | FAILED | **completed** | — |
| Median planning request | 20.791 s | **8.587 s** (includes CLI start-up) | ≤8 s |
| Approval gates observed | 0/0 | 0/0 (action cases stopped at "connect") | 100 % |

**Every case that could execute here completed:** files 1-6 and memory 7-9. Cases 10-20 planned the expected tools but stopped at "connect web/google/slack", because the synthetic Google, Slack and web-research (Tavily) accounts are not connected in this environment. That is an environmental limit, not a product failure. The bridge made 43 CLI calls with 0 errors.

**Not comparable with the baseline:** this run used a different model through a CLI bridge, so neither the latency nor the plan quality compares directly. The 4 over-planning cases and 3 file-search cases that failed before now pass.

**Still open:** ≥16/20 needs the connected test accounts (11 more cases would execute; 3 of them would stop at approval, which the runner never grants). The ≤8 s target was missed by 0.6 s on this harness.

