# Known remaining gaps (2026-12-25, after W01-W09)

Statuses follow the tracker: **TESTED** means automated tests only; nothing below has live or interactive acceptance evidence unless stated.

## Blockers that need you

| Gap | Why | What unblocks it |
|---|---|---|
| Configured AI model is gone | `deepseek/deepseek-v4.1-flash-1017-free` on api.tokenrouter.com returns 404 `model_not_found` for this key. The app cannot plan until you choose another model. | Pick an available model or provider in Settings > AI model. |
| Benchmark targets (≥16/20 completions, ≤8 s median planning) | Rerun 2026-12-25 with Claude Sonnet via a local CLI bridge: 20/20 valid, 9/20 completed (every case runnable here), 8.587 s median. 11 cases need unconnected test accounts. | Connect the synthetic Google, Slack and Tavily accounts, then rerun `uv run python scripts/benchmark.py` with the app's own model. |
| Live connector verification | Gmail, Calendar, Slack, Discord, GitHub and web research are only tested against fakes. Eleven benchmark cases (10-20) needed connections that were not present. | Connect test accounts and run the benchmark and the W-01 flow. |

## Not verified

- **W-01 flagship flow end to end** (Slack + files + Calendar + Gmail with three approvals): never run live.
- **New desktop screens**: covered by 77 component tests, the build and the Electron smoke test, but not clicked through by a person; table layouts are visually unchecked.
- **Accessibility**: labels, roles, focus and announcements were added and unit-tested; no screen-reader or contrast audit was done.
- **Installer**: out of scope for W01-W09.

## Product limitations that remain

- **Audit history before W07** still holds full goals and approval arguments. The chain is append-only, so those events cannot be minimised without breaking verification; deleting a run does not remove them.
- **Financial blocking** is English, pattern-based and instruction-focused. Unusual phrasing or other languages can get past it. There are still no payment tools, and every outbound action needs exact approval.
- **Secret detection** is pattern-based; secrets with no recognisable shape are missed.
- **Profiles** separate people on one Windows account; they are not a security boundary against someone who controls that account.
- **Memory similarity thresholds** (0.92 de-dup, 0.85 goals, keyword fallbacks) are chosen, not tuned. The retrieval evaluation is a small synthetic set (hybrid hit@1 0.938, keyword 0.812). Hybrid search on 1,000 items takes about 130 ms median.
- **Request-again in the UI** only offers expired requests from the newest 100 runs.
- **Token budgets** are enforced only when the provider reports usage. Python threads cannot be force-stopped after a timeout.
- **Recurring-goal grouping** looks at the last 100 runs per profile and is greedy.

## Environment and tooling

- **jsdom is pinned to 31.0.1.** 31.2.0 (Dependabot PR #15) breaks Vitest 5.1.2, so all frontend unit tests fail to load. CI now runs `npm test`, so a future bump will be caught. Dependabot will keep proposing 31.2+ until Vitest is compatible.
- **Windows time zones:** Windows has no tzdata database, so team time zones fall back to a strict format check.
- The renderer bundle is 828 kB (a Vite size warning that predates this work).

## Out of scope (unchanged)

New integrations, MCP or browser automation, CLI automation, mobile, cloud or multi-tenant hosting, SSO, Linux port, installers and signing, P1/P2 roadmap features (templates, Microsoft 365, Salesforce, Jira, Drive, GUI automation, cross-device sync, custom agents, SIEM export).
