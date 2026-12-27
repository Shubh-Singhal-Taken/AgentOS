"""The morning brief's fixed goal and the only tools a brief that starts by itself may use.

Kept apart from brief.py so adaptation can recognise brief runs (and leave them out of "you usually run this"
suggestions) without importing the scheduler.
"""
from __future__ import annotations

BRIEF_GOAL = ("Morning brief: check my busy times on my calendar today, find recent unread email that may need a reply, "
              "and read the latest messages in my Slack channels, then summarise what needs my attention today. "
              "Only read: do not send, post, create or change anything. Leave out any app that is not connected.")

# Reads of the person's own apps. Web tools are left out on purpose: a templated URL could carry email or chat text
# off the machine with nobody looking. File tools are left out too: a brief has no reason to read local files.
BRIEF_TOOLS: frozenset[str] = frozenset({
    "calendar.freebusy",
    "gmail.search", "gmail.read",
    "slack.list_channels", "slack.read_channel_history",
    "discord.read_channel",
    "github.list_issues", "github.list_pull_requests",
    "memory.search",
})
