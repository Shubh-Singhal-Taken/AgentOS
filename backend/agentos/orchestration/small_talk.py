"""Greetings, thanks and "what can you do" are answered at once, without asking an AI model to plan them.

A message like "Hi" is not a task: planning it costs a full model request (thousands of tokens), which on a free tier
can use up the per-minute allowance and fail with a rate-limit error. Only a whole message that is nothing but small
talk matches; "Hi, search for my signature" still goes to the model. The reply is asked as a clarifying question, so the
person's next message (the actual task) is planned as usual, with the greeting kept as context.
"""
from __future__ import annotations

import re

GREETING_REPLY = ("Hi! What would you like me to take care of? Tell me in plain words, for example "
                  "\"find the Atlas budget file and tell me the total\".")
THANKS_REPLY = "You're welcome. What would you like me to do next?"
HELP_REPLY = ("I'm AgentOS. Tell me a goal in plain words: I'll plan the steps, show them to you first, and ask before "
              "anything is sent or changed. What would you like me to do?")

_GREETING = re.compile(r"(hi+|hello+|hey+|hiya|yo|namaste|good (morning|afternoon|evening|day))( there)?")
_THANKS = re.compile(r"(thanks?|thank you( so much| very much)?|thx|ty|ok(ay)?|cool|great|nice)")
_HELP = re.compile(r"(who are you|what are you|what can you do|what do you do|help)")
_NAME = re.compile(r"\s+agent ?os$")
_NOT_WORDS = re.compile(r"[^a-z ]+")
MAX_CHARS = 40


def small_talk_reply(text: str) -> str | None:
    """The fixed reply for a message that is only a greeting, thanks or a question about AgentOS; otherwise None."""
    if len(text) > MAX_CHARS:
        return None
    words = " ".join(_NOT_WORDS.sub(" ", text.lower()).split())
    words = _NAME.sub("", words)
    if _GREETING.fullmatch(words):
        return GREETING_REPLY
    if _THANKS.fullmatch(words):
        return THANKS_REPLY
    if _HELP.fullmatch(words):
        return HELP_REPLY
    return None
