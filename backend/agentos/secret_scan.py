"""Free-text secret detection. Finds things that look like keys, tokens, passwords or private keys in text that is
about to be stored (memory items, run summaries), so they are refused or redacted instead of kept. It reports only the
kind of secret, never the matched value."""
from __future__ import annotations

import re

REDACTED = "[redacted secret]"

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("OpenAI-style API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    ("Google OAuth secret", re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{10,}")),
    ("Google access token", re.compile(r"\bya29\.[A-Za-z0-9_-]{20,}")),
    ("Slack token", re.compile(r"\bxox[abposre]-[A-Za-z0-9-]{10,}")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("Tavily key", re.compile(r"\btvly-[A-Za-z0-9]{20,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("JSON web token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("Discord bot token", re.compile(r"\b[MN][A-Za-z0-9_-]{23,25}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}")),
    ("bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*")),
    ("Stripe key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}")),
    ("Slack webhook", re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/_-]{20,}")),
    ("Discord webhook", re.compile(r"https://(?:[a-z]+\.)?discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}")),
    ("credentials in a URL", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@/]{3,}@")),
    ("password", re.compile(r"(?i)\b(?:password|passwd|pwd|passcode)\s*(?:[:=]|\bis\b)\s*\S{4,}")),
    ("secret value", re.compile(r"(?i)\b(?:api[_ -]?key|secret|token|client[_ -]?secret)\s*[:=]\s*[A-Za-z0-9._~+/-]{16,}")),
)
CARD_KIND = "payment card number"
# Visa, Mastercard, Amex and Discover prefixes, 13-19 digits, optionally in groups split by spaces or dashes.
CARD_CANDIDATE = re.compile(r"\b(?:4|5[1-5]|3[47]|6011)(?:[ -]?\d){11,17}\b")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 1:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def _is_card(match: re.Match[str]) -> bool:
    digits = re.sub(r"[ -]", "", match.group(0))
    return 13 <= len(digits) <= 19 and _luhn_valid(digits)


def find_secret(text: str) -> str | None:
    """The kind of the first secret-looking thing in the text, or None."""
    for kind, pattern in PATTERNS:
        if pattern.search(text):
            return kind
    if any(_is_card(m) for m in CARD_CANDIDATE.finditer(text)):
        return CARD_KIND
    return None


def redact_secrets(text: str) -> str:
    """A copy of the text with every secret-looking match replaced."""
    for _, pattern in PATTERNS:
        text = pattern.sub(REDACTED, text)
    return CARD_CANDIDATE.sub(lambda m: REDACTED if _is_card(m) else m.group(0), text)
