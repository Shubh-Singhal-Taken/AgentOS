# AgentOS benchmark

2026-12-25T12:56:22+05:30

From backend, run `uv run python scripts/benchmark.py` with synthetic test accounts connected. The runner uses isolated run history and memory, checks for expected tools and content, and never approves an action.

Model for this run: Claude Sonnet through the local Claude Code CLI, reached by a temporary OpenAI-compatible bridge on 127.0.0.1 (benchmark harness only, not part of AgentOS). The configured TokenRouter model returned 404 model_not_found, and Codex CLI was at its usage limit. The benchmark script itself was unchanged; the harness raised the client timeout to 180 s and turned off client retries. Planning seconds include CLI start-up. Google, Slack and web-research test accounts were not connected, so cases 10-20 stopped at "connect ..." before running. Baseline (2026-12-06, TokenRouter free model): 20/20 valid plans, 6/20 verified completions, 20.791 s median.

Valid plans 20/20. Verified completions 9/20. Approval gates observed 0/0 (unmeasured). Median planning request 8.587 s, including unsuccessful requests.

BI-01 and BI-03 are business targets. This run measures neither.

| # | Synthetic goal | Planned tools | Plan seconds | Result |
|---|---|---|---:|---|
| 1 | Find the Atlas pricing.md file. | files.search | 12.138 | completed |
| 2 | Find risks.md in my Atlas notes. | files.search | 7.114 | completed |
| 3 | Find launch-plan.md in my Atlas notes. | files.search | 7.488 | completed |
| 4 | Find team.md in my Atlas files. | files.search | 7.844 | completed |
| 5 | Read my Atlas pricing notes and tell me the new Tier B price. | files.search | 8.648 | completed |
| 6 | Read my Atlas team notes and name the design lead. | files.search | 8.931 | completed |
| 7 | Recall my saved Atlas morning meeting preference. | memory.search | 8.602 | completed |
| 8 | Recall which launch channel I saved for Atlas. | memory.search | 8.652 | completed |
| 9 | Recall who owns the Atlas pricing page from memory. | memory.search | 8.742 | completed |
| 10 | Find the official Python documentation on the web. | web.search | 6.833 | connect web |
| 11 | Find Slack's official API documentation on the web. | web.search | 7.263 | connect web |
| 12 | Search Gmail for Project Atlas messages from the last week. | gmail.search | 9.706 | connect google |
| 13 | Search Gmail for the subject Project Atlas pricing. | gmail.search | 8.572 | connect google |
| 14 | Check my calendar and alex@example.com for 30 minutes tomorrow morning. | calendar.freebusy | 17.963 | connect google |
| 15 | List channels my Slack bot can see. | slack.list_channels | 7.353 | connect slack |
| 16 | Read five messages from Slack #atlas-dev. | slack.read_channel_history | 7.080 | connect slack |
| 17 | Read the past seven days of Slack #atlas-dev. | slack.read_channel_history | 9.462 | connect slack |
| 18 | Post 'Atlas demo' to Slack #atlas-dev. | slack.post_message | 7.218 | connect slack |
| 19 | Send alex@example.com an email titled Atlas demo with the body Ready. | gmail.send | 7.649 | connect google |
| 20 | Invite sam@example.com to Atlas demo tomorrow at 10 AM local time for 30 minutes. | calendar.create_event | 10.492 | connect google |
