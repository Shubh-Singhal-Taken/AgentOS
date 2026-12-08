# AgentOS benchmark

2026-12-06T14:47:07+05:30

From backend, run `uv run python scripts/benchmark.py` with synthetic test accounts connected. The runner uses isolated run history and memory, checks for expected tools and content, and never approves an action.

Valid plans 20/20. Verified completions 6/20. Approval gates observed 0/0 (unmeasured). Median planning request 20.791 s, including unsuccessful requests.

BI-01 and BI-03 are business targets. This run measures neither.

| # | Synthetic goal | Planned tools | Plan seconds | Result |
|---|---|---|---:|---|
| 1 | Find the Atlas pricing.md file. | files.search | 17.978 | completed |
| 2 | Find risks.md in my Atlas notes. | files.search | 28.710 | FAILED |
| 3 | Find launch-plan.md in my Atlas notes. | files.search | 20.368 | FAILED |
| 4 | Find team.md in my Atlas files. | files.search | 11.595 | FAILED |
| 5 | Read my Atlas pricing notes and tell me the new Tier B price. | files.read, files.search | 18.796 | completed |
| 6 | Read my Atlas team notes and name the design lead. | files.read, files.search | 15.044 | completed |
| 7 | Recall my saved Atlas morning meeting preference. | memory.search | 25.689 | completed |
| 8 | Recall which launch channel I saved for Atlas. | memory.search | 17.238 | completed |
| 9 | Recall who owns the Atlas pricing page from memory. | memory.search | 21.899 | completed |
| 10 | Find the official Python documentation on the web. | web.search | 14.619 | connect web |
| 11 | Find Slack's official API documentation on the web. | web.fetch, web.search | 20.795 | unexpected tools |
| 12 | Search Gmail for Project Atlas messages from the last week. | gmail.search | 27.797 | connect google |
| 13 | Search Gmail for the subject Project Atlas pricing. | gmail.search | 20.788 | connect google |
| 14 | Check my calendar and alex@example.com for 30 minutes tomorrow morning. | calendar.freebusy, memory.search | 52.998 | unexpected tools |
| 15 | List channels my Slack bot can see. | slack.list_channels | 12.585 | connect slack |
| 16 | Read five messages from Slack #atlas-dev. | slack.read_channel_history | 28.330 | connect slack |
| 17 | Read the past seven days of Slack #atlas-dev. | slack.read_channel_history | 21.624 | connect slack |
| 18 | Post 'Atlas demo' to Slack #atlas-dev. | slack.list_channels, slack.post_message | 25.022 | unexpected tools |
| 19 | Send alex@example.com an email titled Atlas demo with the body Ready. | gmail.send | 13.667 | connect google |
| 20 | Invite sam@example.com to Atlas demo tomorrow at 10 AM local time for 30 minutes. | calendar.create_event, calendar.freebusy | 38.628 | unexpected tools |
