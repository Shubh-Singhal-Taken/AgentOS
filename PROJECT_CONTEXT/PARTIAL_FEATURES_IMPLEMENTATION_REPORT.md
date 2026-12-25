# Partial features implementation report (W01-W09)

Date: 2026-12-25. Detailed evidence per workstream is in `PARTIAL_FEATURES_COMPLETION_TRACKER.md`; open items are in `KNOWN_REMAINING_GAPS.md`.

## Verdict

The partially implemented MVP features are **complete in code and covered by automated tests**. W09 is still partial: the live benchmark rerun (Claude Sonnet via a local CLI bridge, because the configured model is gone) reached 20/20 valid plans and 9/20 verified completions, and 11 cases could not execute without connected test accounts. **Nothing is VERIFIED:** there is no live LLM, connector, W-01, interactive UI or accessibility evidence. Whether the MVP is complete therefore cannot be claimed beyond "TESTED".

| Workstream | Final status |
|---|---|
| W01 AI agents and specialised execution | TESTED |
| W02 Structured goal interpretation | TESTED |
| W03 Tool output validation | TESTED |
| W04 Automatic replanning | TESTED |
| W05 Budgets (A) and idempotency/safe recovery (B) | TESTED |
| W06 Automatic memory and adaptation | TESTED |
| W07 Privacy and security | TESTED |
| W08 Desktop UI completion | TESTED |
| W09 Benchmark and functional reliability | PARTIALLY_IMPLEMENTED (live rerun blocked) |

## Tests

| Suite | Result |
|---|---|
| Backend `uv run pytest -q` | 567 passed (307 at the original baseline, 415 before W05-B, 448 after W06) |
| Frontend `npx vitest run` | 77 passed in 11 files (27 before W08) |
| `npm run typecheck`, `npm run build` | Pass |
| Electron smoke (`npm run smoke`) | `SMOKE PASS: renderer shows "Backend connected"` |
| Live benchmark (Claude Sonnet via a local CLI bridge) | 20/20 valid plans, 9/20 verified completions, 0 unexpected tools, median planning 8.587 s; 11 cases stopped at "connect" (accounts not connected) |

No test failed in the final runs. No test was deleted or weakened. Three earlier tests were adjusted in W06 for the suggestion lifecycle; the tracker lists them.

## Migrations (all with real on-disk upgrade tests)

- **8:** `action_attempts`, `approvals.reissued_from`.
- **9:** `recommendation_states`.
- **10:** memory status, `memory_versions`, `memory_usage`, `team_members`.
- **11:** append-only `policy_versions`, seeded from the saved policy.

## New API endpoints (W05-B to W08)

**Approvals and recommendations**
- `POST /api/approvals/{id}/request-again`
- `POST /api/recommendations/{key}/dismiss`, `POST /api/recommendations/{key}/snooze`

**Memory and team**
- `POST /api/memory/{id}/confirm`, `POST /api/memory/{id}/dismiss`
- `GET /api/memory/{id}/history`, `POST /api/memory/{id}/restore/{version}`, `GET /api/memory/{id}/usage`
- `GET /api/runs/{id}/memory`
- `GET /api/team`, `POST /api/team`, `POST /api/team/{id}`, `DELETE /api/team/{id}`

**Privacy, governance and audit**
- `DELETE /api/runs/{id}`
- `DELETE /api/profiles/{id}`
- `GET /api/settings/policy/history`, `POST /api/settings/policy/restore/{version}`
- `GET /api/audit` gains `event_type`, `actor`, `outcome` and `q` filters.

All changes are additive; existing responses only gained fields.

## New UI components (W08)

- **Run and approval views:** RunResources, ReplanHistory, RunMemoryUsed, DeleteRun, ApprovalHistory, ApprovalPayload.
- **Audit and governance:** AuditFilterBar, PolicyHistory, DeleteProfile.
- **Memory:** MemorySuggestions, MemoryHistory, TeamDirectory, memoryParts.
- **Screens updated:** Workspace, RunList, ApprovalCenter, AuditLogs, Dashboard, Memory, Settings and GovernanceSections.

## Security and privacy implications

**Improvements**
- Audit events keep excerpts, lengths and SHA-256 fingerprints instead of full goals, answers and message bodies.
- Secret-looking text is masked in every audit string, using wider detectors (webhooks, URL credentials, Stripe keys, Luhn-checked card numbers).
- Financial instructions are refused before any model sees them.
- Run and profile deletion never removes the last Admin and never touches another profile's data.
- Policy changes are versioned and append-only, and a restore can never lower a tier.

**Verified by tests**
- Cross-profile and role authorization across 22 private routes.
- Prompt injection from email, Slack, Discord and web content cannot add steps, call tools or skip exact-payload approval.
- Malformed requests return a 4xx, never a 500.

**Unchanged guarantees**
- Approval hashes and the native confirmation.
- Localhost authentication and renderer token isolation; the IPC allowlist grew only by the listed routes.
- The append-only hash chain.

**Residual risks:** older audit events still hold content, and secret and financial detection are pattern-based (see gaps).

## Benchmark comparison

Baseline 2026-12-06: 20/20 valid plans, 6/20 completions, 20.791 s median. Rerun 2026-12-25: 20/20 valid plans, 9/20 completions, 8.587 s median. The rerun used a different model (Claude Sonnet via a local CLI bridge), so it is indicative, not a like-for-like comparison. Root causes for the earlier failures were found and fixed in code:
- file search failed when given a folder name;
- the planner added tools the goals didn't need;
- the model check crashed on an empty model list.

Seven cases were environmental (connectors not connected). Controlled engine tests show 100% approval enforcement (6 of 6 high-impact tools, plus one raised by policy) and 0 false successes across 5 injected failure kinds. These are test results, not benchmark results.

## Product defects vs environmental limitations

| Product defects fixed in this pass | Environmental limitations |
|---|---|
| File search failed on a folder given by name | Configured LLM model not found (404) |
| Planner over-selected tools | Connectors not connected for the benchmark |
| `--llm-check` crashed on a null model list | jsdom 31.2.0 incompatible with Vitest 5.1.2 (pinned 31.0.1; CI now runs frontend tests) |
| Frontend lacked QUEUED and W05-W07 controls | Windows has no tzdata (format-check fallback) |
