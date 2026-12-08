"""Slack connector (bot token, Web API): list channels, read a channel's history and post a message.

The token is the Bot User OAuth Token of the user's own Slack app, which Slack issues when the app is installed to the
workspace (docs/testing/slack-app-manifest.json creates the app with the scopes below). It stays in Windows Credential
Manager or backend/.env and is never logged or returned. The bot reads and posts only where it has been invited.

Posts never notify anyone: the text is escaped, so @channel, @here and <@user> arrive as plain text, and links do not
unfurl. A post counts as verified only after its timestamp (ts) is found again in the channel history.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from agentos.catalog import SlackListChannelsArgs, SlackPostArgs, SlackReadArgs
from agentos.db import Database, utc_now
from agentos.tools.base import ToolContext, ToolError, ToolResult

SLACK_API = "https://slack.com/api"
KEY_NAME = "SLACK_BOT_TOKEN"
WORKSPACE_SETTING = "slack.workspace"
REQUEST_TIMEOUT_S = 20
MAX_RETRY_WAIT_S = 10  # a read waits at most this long when Slack asks it to slow down, then tries once more
DEFAULT_RETRY_AFTER_S = 30
CHANNEL_CACHE_S = 60
CHANNEL_PAGE_SIZE = 200
MAX_CHANNEL_PAGES = 10
MAX_CACHED_NAMES = 2_000
MAX_NAME_LOOKUPS = 50  # per read: message text is untrusted, so a flood of @mentions cannot fan out into calls
RECENT_SCAN_LIMIT = 50
CLOCK_MARGIN_S = 120  # when looking for a post whose reply was lost: this PC's clock may differ from Slack's
CHANNEL_ID = re.compile(r"^[CG][A-Z0-9]{8,}$")
MENTION = re.compile(r"<@([UW][A-Z0-9]+)(?:\|[^<>]*)?>")
MARKUP = re.compile(r"<([^<>|]+)(?:\|([^<>]*))?>")

SCOPE_LABELS: dict[str, str] = {
    "channels:read": "See public channel names",
    "channels:history": "Read messages in channels the bot was invited to",
    "chat:write": "Post messages (only after your approval)",
    "users:read": "See people's names",
}
PRIVATE_SCOPES = ("groups:read", "groups:history")  # optional: private channels the bot was invited to

AUTH_ERRORS = frozenset({"invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired"})
TRANSIENT_ERRORS = frozenset({"ratelimited", "fatal_error", "internal_error", "service_unavailable",
                              "request_timeout"})
# Slack failed while handling a write: part of it may have happened (Slack documents this for fatal_error).
AMBIGUOUS_ERRORS = TRANSIENT_ERRORS - {"ratelimited"}
TOLERATED_NAME_ERRORS = frozenset({"missing_scope", "user_not_found", "ratelimited"})
FORBIDDEN_ERRORS = frozenset({"restricted_action", "restricted_action_read_only_channel",
                              "restricted_action_thread_only_channel", "restricted_action_non_threadable_channel",
                              "no_permission", "ekm_access_denied", "team_access_not_granted", "access_denied"})
MESSAGE_ERRORS = frozenset({"is_archived", "msg_too_long", "no_text", "too_many_attachments"})
SYSTEM_SUBTYPES = frozenset({"channel_join", "channel_leave", "channel_topic", "channel_purpose", "channel_name",
                             "channel_archive", "channel_unarchive", "group_join", "group_leave", "bot_add",
                             "bot_remove"})


class SlackApiError(ToolError):
    """A ToolError that keeps Slack's own error code (for example not_in_channel). maybe_sent: a write reached Slack
    but its answer was lost, so it may have taken effect."""

    def __init__(self, code: str, error_class: str, message: str, *, transient: bool = False,
                 maybe_sent: bool = False) -> None:
        super().__init__(error_class, message, transient=transient)
        self.code = code
        self.maybe_sent = maybe_sent


@dataclass(frozen=True)
class SlackIdentity:
    team: str
    team_url: str
    bot: str
    scopes: tuple[str, ...] | None  # None when Slack did not report the token's scopes

    def missing_scopes(self) -> tuple[str, ...]:
        if self.scopes is None:
            return ()
        return tuple(scope for scope in SCOPE_LABELS if scope not in self.scopes)

    @property
    def private_channels(self) -> bool:
        return self.scopes is None or all(scope in self.scopes for scope in PRIVATE_SCOPES)


def token_problem(token: str) -> str | None:
    """Why a pasted value cannot be the bot token AgentOS needs, or None when it looks right."""
    if token.startswith("xoxe."):
        return ("That token rotates and expires after 12 hours. Turn off token rotation in the app's OAuth & "
                "Permissions page, reinstall the app and paste the new Bot User OAuth Token.")
    if not token.startswith("xoxb-"):
        return "That is not a bot token. Copy the Bot User OAuth Token (it starts with xoxb-) from OAuth & Permissions."
    return None


def escape_text(text: str) -> str:
    """Slack's three control characters, escaped so no part of the text becomes a mention or a link."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plain_text(text: str, names: Mapping[str, str]) -> str:
    """Slack markup turned into readable text: <@U1> → @Sam, <#C1|general> → #general, <url|label> → label (url)."""
    def replace(match: re.Match[str]) -> str:
        target, label = match.group(1), match.group(2) or ""
        if target.startswith("@"):
            return "@" + (label or names.get(target[1:], target[1:]))
        if target.startswith("#"):
            return "#" + (label or target[1:])
        if target.startswith("!"):
            return label or "@" + target[1:].split("^")[0]
        return f"{label} ({target})" if label and label != target else target

    readable = MARKUP.sub(replace, text)
    return readable.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def _same_text(stored: str, sent: str) -> bool:
    """Equal apart from line-ending style and surrounding whitespace."""
    return stored.replace("\r\n", "\n").strip() == sent.replace("\r\n", "\n").strip()


def _permalink(base: str, ts: str) -> str:
    return f"{base}p{ts.replace('.', '')}" if base and ts else ""


def _reason(exc: Exception) -> str:
    return exc.message if isinstance(exc, ToolError) else type(exc).__name__


def _retry_after(response: httpx.Response) -> int:
    try:
        return max(1, int(response.headers.get("retry-after", DEFAULT_RETRY_AFTER_S)))
    except ValueError:
        return DEFAULT_RETRY_AFTER_S


def _iso(ts: Any) -> str:
    try:
        return datetime.fromtimestamp(float(ts), UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return ""


def _api_error(code: str, body: Mapping[str, Any]) -> SlackApiError:
    if code in AUTH_ERRORS:
        return SlackApiError(code, "not_connected", f"Slack rejected the bot token ({code}). Reconnect Slack in "
                                                    "Integrations.")
    if code == "missing_scope":
        needed = str(body.get("needed", ""))[:100] or "a needed"
        return SlackApiError(code, "forbidden", f"The Slack app is missing the {needed} permission. Add it under OAuth "
                                                "& Permissions → Bot Token Scopes, reinstall the app and paste the new "
                                                "token in Integrations.")
    if code == "channel_not_found":
        return SlackApiError(code, "not_found", "Slack could not find that channel. A private channel is visible only "
                                                "after the bot is invited to it.")
    if code == "not_in_channel":
        return SlackApiError(code, "forbidden", "The bot is not in that channel. In Slack, type /invite and the bot's "
                                                "name in the channel, then try again.")
    if code in FORBIDDEN_ERRORS:
        return SlackApiError(code, "forbidden", f"Slack does not allow the bot to do this here ({code}).")
    if code in TRANSIENT_ERRORS:
        return SlackApiError(code, "transient", f"Slack is busy ({code}). Try again shortly.", transient=True)
    if code in MESSAGE_ERRORS:
        return SlackApiError(code, "validation", f"Slack refused the message ({code}).")
    return SlackApiError(code, "failed", f"Slack refused the request ({code}).")


class SlackClient:
    def __init__(self, read_token: Callable[[], str | None], *, transport: httpx.BaseTransport | None = None,
                 timeout: float = REQUEST_TIMEOUT_S, sleep: Callable[[float], None] = time.sleep) -> None:
        self._read_token = read_token
        self._transport = transport
        self._timeout = timeout
        self._sleep = sleep
        self._rejected: tuple[str, str] | None = None  # (fingerprint of the saved token Slack refused, its reason)
        self._identity: tuple[str, SlackIdentity] | None = None

    def token_state(self) -> tuple[str, str]:
        """("missing" | "rejected" | "ok", Slack's reason when rejected)."""
        token = self._read_token()
        if not token:
            return "missing", ""
        if self._rejected and self._rejected[0] == _fingerprint(token):
            return "rejected", self._rejected[1]
        return "ok", ""

    def ready(self) -> bool:
        return self.token_state()[0] == "ok"

    def call(self, api_method: str, *, params: Mapping[str, Any] | None = None,
             body: Mapping[str, Any] | None = None, token: str | None = None) -> dict[str, Any]:
        """One Web API call: GET with params for reads, POST with a JSON body for writes."""
        return self._call(api_method, params=params, body=body, token=token)[0]

    def whoami(self, token: str | None = None) -> SlackIdentity:
        """Workspace, bot name and granted scopes. With a token, checks that token before it is saved."""
        data, headers = self._call("auth.test", params=None, body=None, token=token)
        raw_scopes = headers.get("x-oauth-scopes")
        scopes = None if raw_scopes is None else tuple(s.strip() for s in raw_scopes.split(",") if s.strip())
        url = str(data.get("url", ""))
        team_url = url if not url or url.endswith("/") else url + "/"  # no URL: messages simply carry no link
        identity = SlackIdentity(team=str(data.get("team", "")), team_url=team_url,
                                 bot=str(data.get("user", "")) or "bot", scopes=scopes)
        self._identity = (_fingerprint(token or self._read_token() or ""), identity)
        return identity

    def identity(self) -> SlackIdentity:
        cached = self._identity
        if cached and cached[0] == _fingerprint(self._read_token() or ""):
            return cached[1]
        return self.whoami()

    def revoke(self) -> bool | None:
        """Revoke the saved token with Slack. None: no token saved; False: Slack did not confirm the revoke."""
        token = self._read_token()
        if not token:
            return None
        self._identity = None
        try:
            return bool(self.call("auth.revoke", token=token).get("revoked"))
        except ToolError:
            return False

    def _call(self, api_method: str, *, params: Mapping[str, Any] | None, body: Mapping[str, Any] | None,
              token: str | None) -> tuple[dict[str, Any], httpx.Headers]:
        saved = token is None
        token = token or self._read_token()
        if not token:
            raise ToolError("not_connected", f"Slack is not connected. Add the bot token in Integrations ({KEY_NAME}).")
        response = self._send(api_method, token, params, body)
        if response.status_code == 429 and body is None and _retry_after(response) <= MAX_RETRY_WAIT_S:
            self._sleep(_retry_after(response))  # reads only: a refused write is reported, never repeated here
            response = self._send(api_method, token, params, body)
        if response.status_code == 429:
            raise SlackApiError("ratelimited", "transient", "Slack is limiting how fast AgentOS can call it. Try again "
                                f"in about {_retry_after(response)} seconds.", transient=True)
        write = body is not None
        if response.status_code >= 500:
            raise SlackApiError("http_error", "transient", f"Slack is busy (HTTP {response.status_code}).",
                                transient=True, maybe_sent=write)
        if response.status_code >= 400:
            raise SlackApiError("http_error", "failed", f"Slack refused the request (HTTP {response.status_code}).")
        try:
            data = response.json()
        except ValueError as exc:
            raise SlackApiError("bad_response", "transient", "Slack sent an answer AgentOS could not read.",
                                transient=True, maybe_sent=write) from exc
        fingerprint = _fingerprint(token)
        if not isinstance(data, dict) or not data.get("ok"):
            body_data = data if isinstance(data, dict) else {}
            code = str(body_data.get("error", "unknown_error"))[:60]
            if saved and code in AUTH_ERRORS:
                self._rejected = (fingerprint, code)  # the card shows "reconnect" until Slack accepts a token again
            error = _api_error(code, body_data)
            error.maybe_sent = write and code in AMBIGUOUS_ERRORS
            raise error
        if self._rejected and self._rejected[0] == fingerprint:
            self._rejected = None  # Slack accepts this token again (for example after the app was reinstalled)
        return data, response.headers

    def _send(self, api_method: str, token: str, params: Mapping[str, Any] | None,
              body: Mapping[str, Any] | None) -> httpx.Response:
        url = f"{SLACK_API}/{api_method}"
        headers = {"Authorization": f"Bearer {token}"}
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                if body is None:
                    return client.get(url, headers=headers, params=dict(params or {}))
                return client.post(url, headers={**headers, "Content-Type": "application/json; charset=utf-8"},
                                   content=json.dumps(dict(body)))
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:  # never reached Slack
            raise SlackApiError("network", "transient", f"Could not reach Slack ({type(exc).__name__}).",
                                transient=True) from exc
        except httpx.TimeoutException as exc:  # the request may have arrived; only its answer is missing
            raise SlackApiError("timeout", "transient", "Slack did not answer in time.", transient=True,
                                maybe_sent=body is not None) from exc
        except httpx.HTTPError as exc:
            raise SlackApiError("network", "transient", f"The connection to Slack broke ({type(exc).__name__}).",
                                transient=True, maybe_sent=body is not None) from exc


class SlackTools:
    def __init__(self, client: SlackClient, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._client = client
        self._clock = clock
        self._channel_cache: tuple[float, tuple[dict[str, Any], ...]] | None = None
        self._names: dict[str, str] = {}

    def list_channels(self, args: SlackListChannelsArgs, context: ToolContext) -> ToolResult:
        channels = [{"id": str(c.get("id", "")), "name": str(c.get("name", "")), "is_private": bool(c.get("is_private")),
                     "is_member": bool(c.get("is_member")), "members": int(c.get("num_members") or 0)}
                    for c in self._all_channels(fresh=True)]
        ordered = sorted(channels, key=lambda c: (not c["is_member"], c["name"]))
        member_of = sum(1 for c in channels if c["is_member"])
        return ToolResult(ordered[:args.limit], f"Found {len(channels)} channel(s); the bot is a member of {member_of}.")

    def read_channel_history(self, args: SlackReadArgs, context: ToolContext) -> ToolResult:
        channel_id, name = self._member_channel(args.channel)
        base = self._permalink_base(channel_id)
        params: dict[str, Any] = {"channel": channel_id, "limit": args.limit}
        if args.days:
            params["oldest"] = f"{(self._clock() - timedelta(days=args.days)).timestamp():.6f}"
        data = self._client.call("conversations.history", params=params)
        messages = [m for m in reversed(data.get("messages") or [])  # Slack returns newest first
                    if isinstance(m, dict) and m.get("subtype") not in SYSTEM_SUBTYPES]
        names = self._resolve_names(messages)
        items = [{"author": self._author(m, names), "text": plain_text(str(m.get("text", "")), names),
                  "time": _iso(m.get("ts")), "permalink": _permalink(base, str(m.get("ts", ""))),
                  "replies": int(m.get("reply_count") or 0)} for m in messages]
        window = f" from the last {args.days} day(s)" if args.days else ""
        more = " Older messages exist." if data.get("has_more") else ""
        return ToolResult(items, f"Read {len(items)} message(s){window} from #{name}.{more}")

    def post_message(self, args: SlackPostArgs, context: ToolContext) -> ToolResult:
        channel_id, name = self._member_channel(args.channel)
        base = self._permalink_base(channel_id)  # everything that can fail before the post happens first
        text = escape_text(args.text)
        started = self._clock()
        try:
            posted = self._client.call("chat.postMessage", body={
                "channel": channel_id, "text": text, "parse": "none", "link_names": False, "unfurl_links": False,
                "unfurl_media": False})
        except SlackApiError as exc:
            if not exc.maybe_sent:
                raise  # Slack refused it, or the request never reached Slack: nothing was posted
            return self._unconfirmed_post(channel_id, name, text, base, started, exc.message)
        ts = str(posted.get("ts", ""))
        try:  # the post already happened: a failing check must not look like a failed post (no duplicate retries)
            found, problem = self._find(channel_id, ts), ""
        except Exception as exc:  # noqa: BLE001 - any failure here is reported as "not checked", never raised
            found, problem = None, f" (the check failed: {_reason(exc)})"
        verified = found is not None and _same_text(str(found.get("text", "")), text)
        verification = (f"Found the message in the history of #{name} (ts {ts})." if verified
                        else f"The message was posted in #{name} but was not found in the channel history with the "
                             f"same text{problem}.")
        return ToolResult({"ts": ts, "channel": f"#{name}", "permalink": _permalink(base, ts)},
                          f"Posted a message in #{name}.", verified=verified, verification=verification)

    def recover_post(self, args: SlackPostArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: find an earlier post of exactly this text by the bot since the earlier attempt began."""
        if not context.attempt_started_at:
            return None
        channel_id, name = self._member_channel(args.channel)
        base = self._permalink_base(channel_id)
        started = datetime.fromisoformat(context.attempt_started_at.replace("Z", "+00:00"))
        match = self._find_recent(channel_id, escape_text(args.text), started)
        if match is None:
            return None
        ts = str(match.get("ts", ""))
        return ToolResult({"ts": ts, "channel": f"#{name}", "permalink": _permalink(base, ts)},
                          f"The message had already been posted in #{name}.",
                          verification=f"Found the earlier post in the history of #{name} (ts {ts}).")

    def _unconfirmed_post(self, channel_id: str, name: str, text: str, base: str, started: datetime,
                          reason: str) -> ToolResult:
        """Slack's answer to the post was lost. Look for the message instead of reporting a failure that would invite
        a second post."""
        try:
            match = self._find_recent(channel_id, text, started)
        except Exception:  # noqa: BLE001 - the lookup is best effort; the result below stays "not confirmed"
            match = None
        if match is not None:
            ts = str(match.get("ts", ""))
            return ToolResult({"ts": ts, "channel": f"#{name}", "permalink": _permalink(base, ts)},
                              f"Posted a message in #{name}.", verification=f"Slack's reply was lost ({reason}), but "
                              f"the message was found in the history of #{name} (ts {ts}).")
        return ToolResult({"ts": "", "channel": f"#{name}", "permalink": ""},
                          f"Slack did not confirm the post in #{name}.", verified=False,
                          verification=f"Slack did not confirm the post ({reason}) and it is not in #{name} yet. It may "
                                       f"still have gone through: check #{name} before running this again.")

    def _find(self, channel_id: str, ts: str) -> dict[str, Any] | None:
        if not ts:
            return None
        data = self._client.call("conversations.history", params={
            "channel": channel_id, "latest": ts, "oldest": ts, "inclusive": "true", "limit": 1})
        return next((m for m in data.get("messages") or [] if isinstance(m, dict) and m.get("ts") == ts), None)

    def _find_recent(self, channel_id: str, text: str, started: datetime) -> dict[str, Any] | None:
        """A bot message with exactly this text posted since the attempt began (allowing for clock differences)."""
        oldest = (started - timedelta(seconds=CLOCK_MARGIN_S)).timestamp()
        data = self._client.call("conversations.history", params={
            "channel": channel_id, "oldest": f"{oldest:.6f}", "limit": RECENT_SCAN_LIMIT})
        return next((m for m in data.get("messages") or [] if isinstance(m, dict) and m.get("bot_id")
                     and _same_text(str(m.get("text", "")), text)), None)

    def _permalink_base(self, channel_id: str) -> str:
        team_url = self._client.identity().team_url
        return f"{team_url}archives/{channel_id}/" if team_url else ""

    def _all_channels(self, *, fresh: bool = False) -> tuple[dict[str, Any], ...]:
        cached = self._channel_cache
        if not fresh and cached and time.monotonic() - cached[0] < CHANNEL_CACHE_S:
            return cached[1]
        try:
            channels = self._list_channels("public_channel,private_channel")
        except SlackApiError as exc:
            if exc.code != "missing_scope":
                raise
            channels = self._list_channels("public_channel")  # the app has no private-channel scopes
        self._channel_cache = (time.monotonic(), channels)
        return channels

    def _list_channels(self, types: str) -> tuple[dict[str, Any], ...]:
        channels: list[dict[str, Any]] = []
        cursor = ""
        for _ in range(MAX_CHANNEL_PAGES):
            params: dict[str, Any] = {"types": types, "exclude_archived": "true", "limit": CHANNEL_PAGE_SIZE}
            if cursor:
                params["cursor"] = cursor
            data = self._client.call("conversations.list", params=params)
            channels.extend(c for c in data.get("channels") or [] if isinstance(c, dict) and c.get("id"))
            cursor = str((data.get("response_metadata") or {}).get("next_cursor") or "")
            if not cursor:
                break
        return tuple(channels)

    def _channel(self, raw: str) -> dict[str, Any]:
        text = raw.strip().lstrip("#").strip()
        if CHANNEL_ID.match(text):
            return self._client.call("conversations.info", params={"channel": text}).get("channel") or {"id": text}
        name = text.lower()
        cached = self._channel_cache
        warm = cached is not None and time.monotonic() - cached[0] < CHANNEL_CACHE_S
        for fresh in ((False, True) if warm else (True,)):  # a cached list may predate a new channel or an invite
            match = next((c for c in self._all_channels(fresh=fresh) if str(c.get("name", "")).lower() == name), None)
            if match is not None and (match.get("is_member") or fresh):
                return match
        raise ToolError("not_found", f"No channel named #{name} that the bot can see. Check the name; a private "
                                     "channel appears only after the bot is invited to it.")

    def _member_channel(self, raw: str) -> tuple[str, str]:
        channel = self._channel(raw)
        channel_id, name = str(channel["id"]), str(channel.get("name") or channel["id"])
        if channel.get("is_member") is False:
            bot = self._client.identity().bot
            raise ToolError("forbidden", f"The bot is not in #{name}. In Slack, open #{name} and type /invite @{bot}, "
                                         "then try again.")
        return channel_id, name

    def _resolve_names(self, messages: list[dict[str, Any]]) -> dict[str, str]:
        wanted = {str(m["user"]) for m in messages if m.get("user")}
        wanted |= {uid for m in messages for uid in MENTION.findall(str(m.get("text", "")))}
        if len(self._names) > MAX_CACHED_NAMES:
            self._names = {}
        for user_id in sorted(wanted - self._names.keys())[:MAX_NAME_LOOKUPS]:
            try:
                user = self._client.call("users.info", params={"user": user_id}).get("user") or {}
            except SlackApiError as exc:
                if exc.code not in TOLERATED_NAME_ERRORS:
                    raise
                if exc.code == "ratelimited":
                    break  # names are a nicety: the rest show as Slack user IDs rather than failing the read
                continue
            profile = user.get("profile") or {}
            self._names[user_id] = str(profile.get("display_name") or profile.get("real_name") or user.get("name")
                                       or user_id)
        return {uid: self._names.get(uid, uid) for uid in wanted}

    @staticmethod
    def _author(message: Mapping[str, Any], names: Mapping[str, str]) -> str:
        if message.get("user"):
            return names.get(str(message["user"]), str(message["user"]))
        bot = message.get("bot_profile") or {}
        return str(bot.get("name") or message.get("username") or "a bot")


def remember_workspace(db: Database, identity: SlackIdentity) -> None:
    """The workspace and bot names shown on the Integrations card (never the token)."""
    db.execute(
        "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (WORKSPACE_SETTING, json.dumps({"team": identity.team, "bot": identity.bot}), utc_now()),
    )


def remembered_workspace(db: Database) -> dict[str, str] | None:
    row = db.query_one("SELECT value_json FROM settings WHERE key = ?", (WORKSPACE_SETTING,))
    if row is None:
        return None
    value = json.loads(row["value_json"])
    return {"team": str(value.get("team", "")), "bot": str(value.get("bot", ""))}


def forget_workspace(db: Database) -> None:
    db.execute("DELETE FROM settings WHERE key = ?", (WORKSPACE_SETTING,))
