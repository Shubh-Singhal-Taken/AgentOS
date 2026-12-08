"""Discord connector (bot token, REST API v10): read a channel and post a message.

Posts never ping anyone (allowed_mentions is empty, so @everyone, roles and users are not notified) and every post is
read back to verify it. The bot token stays in Windows Credential Manager or backend/.env and is never logged.
Channels are found by name across the servers the bot has joined, or given directly by ID.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from agentos.catalog import DiscordPostArgs, DiscordReadArgs
from agentos.tools.base import ToolContext, ToolError, ToolResult

DISCORD_API = "https://discord.com/api/v10"
KEY_NAME = "DISCORD_BOT_TOKEN"
USER_AGENT = "DiscordBot (https://example.com/agentos, 0.1.0)"
REQUEST_TIMEOUT_S = 20
TEXT_CHANNEL_TYPES = frozenset({0, 5})  # text and announcement channels
SNOWFLAKE = re.compile(r"^\d{17,20}$")
CHANNEL_CACHE_S = 60
NONCE_CHARS = 25  # Discord's maximum nonce length
RECOVERY_SCAN = 50


class DiscordClient:
    def __init__(self, read_token: Callable[[], str | None], *, transport: httpx.BaseTransport | None = None,
                 timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._read_token = read_token
        self._transport = transport
        self._timeout = timeout

    def ready(self) -> bool:
        return bool(self._read_token())

    def request(self, method: str, path: str, *, json: dict[str, Any] | None = None,
                params: dict[str, Any] | None = None, token: str | None = None) -> Any:
        token = token or self._read_token()
        if not token:
            raise ToolError("not_connected", f"Discord is not connected. Add the bot token in Integrations ({KEY_NAME}).")
        headers = {"Authorization": f"Bot {token}", "User-Agent": USER_AGENT}
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                response = client.request(method, f"{DISCORD_API}{path}", headers=headers, json=json, params=params)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # never reached Discord
            raise ToolError("transient", f"Could not reach Discord ({type(exc).__name__}).", transient=True,
                            maybe_sent=False) from exc
        except httpx.TimeoutException as exc:
            raise ToolError("transient", "Discord did not answer in time.", transient=True) from exc
        except httpx.HTTPError as exc:
            raise ToolError("transient", f"Could not reach Discord ({type(exc).__name__}).", transient=True) from exc
        _raise_for_status(response)
        return response.json() if response.content else None

    def whoami(self, token: str | None = None) -> str:
        """The bot's username. With a token, checks that token before it is saved."""
        me = self.request("GET", "/users/@me", token=token)
        return str(me.get("username", "bot"))


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    if status == 401:
        raise ToolError("not_connected", "Discord rejected the bot token. Reconnect Discord in Integrations.")
    if status == 403:
        raise ToolError("forbidden", "The bot is not allowed to do this here. Check its permissions in that channel.")
    if status == 404:
        raise ToolError("not_found", "Discord could not find that channel or message.")
    if status == 429:  # refused before it ran: nothing was posted
        raise ToolError("transient", f"Discord is busy (HTTP {status}). Try again shortly.", transient=True,
                        maybe_sent=False)
    if status >= 500:
        raise ToolError("transient", f"Discord is busy (HTTP {status}). Try again shortly.", transient=True)
    try:
        detail = str(response.json().get("message", ""))[:200]
    except ValueError:
        detail = ""
    raise ToolError("failed", f"Discord refused the request (HTTP {status}){': ' + detail if detail else ''}.")


class DiscordTools:
    def __init__(self, client: DiscordClient) -> None:
        self._client = client
        self._channels: dict[str, tuple[float, str, str]] = {}

    def _channel(self, raw: str) -> tuple[str, str]:
        """(channel ID, channel name) for '#name', 'name' or a channel ID."""
        text = raw.strip().lstrip("#").strip()
        if SNOWFLAKE.match(text):
            channel = self._client.request("GET", f"/channels/{text}")
            return str(channel["id"]), str(channel.get("name", text))
        name = text.lower()
        cached = self._channels.get(name)
        if cached and time.monotonic() - cached[0] < CHANNEL_CACHE_S:
            return cached[1], cached[2]
        matches: list[tuple[str, str, str]] = []
        for guild in self._client.request("GET", "/users/@me/guilds") or []:
            for channel in self._client.request("GET", f"/guilds/{guild['id']}/channels") or []:
                if channel.get("type") in TEXT_CHANNEL_TYPES and str(channel.get("name", "")).lower() == name:
                    matches.append((str(channel["id"]), str(channel["name"]), str(guild.get("name", "a server"))))
        if not matches:
            raise ToolError("not_found", f"No text channel named #{name} in the servers the bot has joined.")
        if len(matches) > 1:
            servers = ", ".join(m[2] for m in matches)
            raise ToolError("validation", f"#{name} exists in several servers ({servers}); use the channel ID instead.")
        channel_id, channel_name, _ = matches[0]
        self._channels[name] = (time.monotonic(), channel_id, channel_name)
        return channel_id, channel_name

    def read_channel(self, args: DiscordReadArgs, context: ToolContext) -> ToolResult:
        channel_id, name = self._channel(args.channel)
        messages = self._client.request("GET", f"/channels/{channel_id}/messages", params={"limit": args.limit}) or []
        items = [{"author": (m.get("author") or {}).get("global_name") or (m.get("author") or {}).get("username", ""),
                  "content": m.get("content", ""), "time": m.get("timestamp", "")} for m in reversed(messages)]
        note = ""
        if items and not any(item["content"] for item in items):
            note = " The messages came back without text: turn on Message Content Intent for the bot."
        return ToolResult(items, f"Read {len(items)} message(s) from #{name}.{note}")

    def recover_post(self, args: DiscordPostArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: find an earlier post of exactly this text by a bot among the channel's recent messages."""
        channel_id, name = self._channel(args.channel)
        recent = self._client.request("GET", f"/channels/{channel_id}/messages", params={"limit": RECOVERY_SCAN}) or []
        nonce = (context.idempotency_key or "")[:NONCE_CHARS]
        match = next((m for m in recent if isinstance(m, dict) and (m.get("author") or {}).get("bot")
                      and (m.get("content") == args.content or (nonce and m.get("nonce") == nonce))), None)
        if match is None:
            return None
        return ToolResult({"message_id": str(match["id"]), "channel": f"#{name}"},
                          f"The message had already been posted in #{name}.",
                          verification=f"Found the earlier post in #{name}'s recent messages.")

    def post_message(self, args: DiscordPostArgs, context: ToolContext) -> ToolResult:
        channel_id, name = self._channel(args.channel)
        body: dict[str, Any] = {"content": args.content, "allowed_mentions": {"parse": []}}
        if context.idempotency_key:  # Discord returns the existing message instead of posting the same nonce twice
            body |= {"nonce": context.idempotency_key[:NONCE_CHARS], "enforce_nonce": True}
        posted = self._client.request("POST", f"/channels/{channel_id}/messages", json=body)
        message_id = str(posted["id"])
        try:  # the post already happened: a failing check must not look like a failed post (no duplicate retries)
            check, problem = self._client.request("GET", f"/channels/{channel_id}/messages/{message_id}") or {}, ""
        except ToolError as exc:
            check, problem = {}, f" (the check failed: {exc.message})"
        verified = check.get("content") == args.content
        verification = (f"Read the message back from #{name}." if verified
                        else f"The message was posted in #{name} but could not be read back with the same text"
                             f"{problem}.")
        return ToolResult({"message_id": message_id, "channel": f"#{name}"}, f"Posted a message in #{name}.",
                          verified=verified, verification=verification)
