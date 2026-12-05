"""Read-only check of the real Google, Slack and Discord connections (the integration smoke test).

Usage, from backend/:
    uv run python scripts/check_connectors.py [--channel atlas-dev]

- Google: shows the signed-in account, runs one Gmail search and one Calendar free/busy query for tomorrow.
- Slack: lists the channels the bot can see and reads the last messages of the channel.
- Discord: reads the last messages of the channel.
- Google is required; of Slack and Discord, every connected one is checked and at least one must be connected.
- Nothing is sent, posted, drafted or invited. Tokens are never printed.
Connect the apps first in AgentOS → Integrations (the sign-in and the bot tokens are stored there).
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from agentos.catalog import (CalendarFreeBusyArgs, DiscordReadArgs, GmailSearchArgs,  # noqa: E402
                             SlackListChannelsArgs, SlackReadArgs)
from agentos.credentials import get_secret, load_dev_env  # noqa: E402
from agentos.db import Database  # noqa: E402
from agentos.tools.base import ToolContext, ToolError, ToolRegistry  # noqa: E402
from agentos.tools.setup import build_connectors  # noqa: E402

CTX = ToolContext(run_id="0" * 32, step_key="CHECK", profile_id="0" * 32)


def check(registry: ToolRegistry, label: str, tool: str, args: object) -> bool:
    try:
        result = registry.run(tool, args, CTX)  # type: ignore[arg-type]
    except ToolError as exc:
        sys.stdout.write(f"FAIL  {label}: [{exc.error_class}] {exc.message}\n")
        return False
    sys.stdout.write(f"OK    {label}: {result.summary}\n")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--channel", default="atlas-dev")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]  # Windows consoles

    load_dev_env()
    db = Database.open_default()  # read the connector settings saved by the app; nothing is written
    registry, _ = build_connectors(db, get_secret)
    states = {state.name: state for state in registry.connector_states()}
    passed = True

    google = states["google"]
    sys.stdout.write(f"\nGoogle: {google.detail}\n")
    if google.ready:
        tomorrow = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
        passed &= check(registry, "Gmail search", "gmail.search", GmailSearchArgs(query="newer_than:7d", max_results=3))
        account = google.detail.removeprefix("Connected as ").strip()
        attendees = [account] if "@" in account else ["primary@example.com"]
        passed &= check(registry, "Calendar free/busy", "calendar.freebusy", CalendarFreeBusyArgs(
            attendees=attendees, time_min=tomorrow, time_max=tomorrow + timedelta(hours=9), duration_minutes=30))
    else:
        passed = False

    chat_checked = False
    slack = states["slack"]
    sys.stdout.write(f"\nSlack: {slack.detail}\n")
    if slack.ready:
        chat_checked = True
        passed &= check(registry, "List channels", "slack.list_channels", SlackListChannelsArgs(limit=10))
        passed &= check(registry, f"Read #{args.channel}", "slack.read_channel_history",
                        SlackReadArgs(channel=args.channel, limit=5))

    discord = states["discord"]
    sys.stdout.write(f"\nDiscord: {discord.detail}\n")
    if discord.ready:
        chat_checked = True
        passed &= check(registry, f"Read #{args.channel}", "discord.read_channel",
                        DiscordReadArgs(channel=args.channel, limit=5))

    if not chat_checked:
        sys.stdout.write("\nConnect Slack or Discord in Integrations to check team chat.\n")
        passed = False

    sys.stdout.write("\nCONNECTORS CHECK PASS\n" if passed else "\nCONNECTORS CHECK: see the lines above\n")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
