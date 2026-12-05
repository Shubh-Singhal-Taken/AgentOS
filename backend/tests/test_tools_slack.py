"""Slack connector against a fake Slack Web API (httpx.MockTransport). Nothing is sent to Slack."""
import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from agentos.catalog import SlackListChannelsArgs, SlackPostArgs, SlackReadArgs
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.slack import SlackClient, SlackTools, token_problem

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
TOKEN = "xoxb-synthetic-test-token"
ATLAS_DEV = "C0ATLASDEV1"
RANDOM = "C0RANDOM001"
ALL_SCOPES = "channels:read,channels:history,groups:read,groups:history,chat:write,users:read"
POST_TS = "1764760000.000300"


class FakeSlack:
    """Answers like the Slack Web API for one workspace with #atlas-dev (bot invited) and #random (not invited)."""

    def __init__(self, *, error: str | None = None, status: int = 200, scopes: str = ALL_SCOPES,
                 rate_limited: dict[str, int] | None = None, lose_posts: bool = False,
                 no_private_scopes: bool = False, post_reply: str = "ok", post_error: str | None = None) -> None:
        self.error, self.status, self.scopes = error, status, scopes
        self.rate_limited = dict(rate_limited or {})
        self.lose_posts, self.no_private_scopes = lose_posts, no_private_scopes
        self.post_reply, self.post_error = post_reply, post_error  # post_reply: ok | timeout | connect_error
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.posted: list[dict[str, Any]] = []
        self.stored: list[dict[str, Any]] = []
        self.history = [  # newest first, as Slack returns it
            {"ts": "1764756300.000200", "user": "U0SAM", "reply_count": 2,
             "text": "Pricing page is ready &amp; live: <https://example.com/pricing|the draft>"},
            {"ts": "1764752400.000150", "subtype": "channel_join", "user": "U0BOT", "text": "<@U0BOT> has joined"},
            {"ts": "1764748800.000100", "user": "U0ALEX", "text": "Export slipped a week. <@U0SAM> see <#C0RANDOM001|random>"},
        ]
        self.channels = {ATLAS_DEV: {"id": ATLAS_DEV, "name": "atlas-dev", "is_member": True, "num_members": 3},
                         RANDOM: {"id": RANDOM, "name": "random", "is_member": False, "num_members": 9}}

    def method_calls(self, name: str) -> list[dict[str, str]]:
        return [params for method, params in self.calls if method == name]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.removeprefix("/api/")
        params = dict(request.url.params)
        self.calls.append((method, params))
        if request.headers["authorization"] != f"Bearer {TOKEN}":
            return httpx.Response(200, json={"ok": False, "error": "invalid_auth"})
        if self.rate_limited.get(method):
            self.rate_limited[method] -= 1
            return httpx.Response(429, headers={"retry-after": "2"}, json={"ok": False, "error": "ratelimited"})
        if self.status != 200:
            return httpx.Response(self.status, text="upstream error")
        if self.error:
            return httpx.Response(200, json={"ok": False, "error": self.error, "needed": "chat:write"})
        return httpx.Response(200, headers={"x-oauth-scopes": self.scopes}, json=self._answer(method, params, request))

    def _answer(self, method: str, params: dict[str, str], request: httpx.Request) -> dict[str, Any]:
        if method == "auth.test":
            return {"ok": True, "url": "https://agentos-test.slack.com/", "team": "AgentOS Test", "user": "agentos"}
        if method == "auth.revoke":
            return {"ok": True, "revoked": True}
        if method == "conversations.list":
            if self.no_private_scopes and "private_channel" in params["types"]:
                return {"ok": False, "error": "missing_scope", "needed": "groups:read"}
            return {"ok": True, "channels": list(self.channels.values()), "response_metadata": {"next_cursor": ""}}
        if method == "conversations.info":
            channel = self.channels.get(params["channel"])
            return {"ok": True, "channel": channel} if channel else {"ok": False, "error": "channel_not_found"}
        if method == "users.info":
            people = {"U0SAM": {"name": "sam", "profile": {"display_name": "Sam"}},
                      "U0ALEX": {"name": "alex", "profile": {"display_name": "", "real_name": "Alex Kim"}}}
            person = people.get(params["user"])
            return {"ok": True, "user": person} if person else {"ok": False, "error": "user_not_found"}
        if method == "conversations.history" and "latest" in params:  # the read-back of one post
            return {"ok": True, "messages": [m for m in self.stored if m["ts"] == params["latest"]]}
        if method == "conversations.history":
            return {"ok": True, "messages": [*reversed(self.stored), *self.history], "has_more": False}
        if method == "chat.postMessage":
            return self._post(request)
        return {"ok": False, "error": "unknown_method"}

    def _post(self, request: httpx.Request) -> dict[str, Any]:
        body = json.loads(request.content)
        if self.post_reply == "connect_error":
            raise httpx.ConnectError("connection refused", request=request)  # never reached Slack
        if self.post_error:
            return {"ok": False, "error": self.post_error}
        self.posted.append(body)
        if not self.lose_posts:
            self.stored.append({"ts": POST_TS, "text": body["text"], "bot_id": "B0AGENTOS"})
        if self.post_reply == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)  # Slack posted it, but the answer was lost
        return {"ok": True, "channel": body["channel"], "ts": POST_TS, "message": {"ts": POST_TS, "text": body["text"]}}


def client_for(fake: FakeSlack, sleeps: list[float] | None = None, token: str | None = TOKEN) -> SlackClient:
    return SlackClient(lambda: token, transport=httpx.MockTransport(fake), sleep=(sleeps if sleeps is not None else []).append)


def tools(fake: FakeSlack, **kwargs: Any) -> SlackTools:
    return SlackTools(client_for(fake), **kwargs)


def test_reads_history_oldest_first_with_names_links_and_without_join_noise() -> None:
    result = tools(FakeSlack()).read_channel_history(SlackReadArgs(channel="#atlas-dev", limit=10), CTX)

    first, second = result.output
    assert [first["author"], second["author"]] == ["Alex Kim", "Sam"]
    assert first["text"] == "Export slipped a week. @Sam see #random"
    assert second["text"] == "Pricing page is ready & live: the draft (https://example.com/pricing)"
    assert first["time"] == "2025-12-03T08:00:00+00:00"
    assert second["permalink"] == f"https://agentos-test.slack.com/archives/{ATLAS_DEV}/p1764756300000200"
    assert second["replies"] == 2
    assert result.summary == "Read 2 message(s) from #atlas-dev."


def test_days_reads_only_the_recent_window() -> None:
    fake = FakeSlack()
    now = datetime(2026, 12, 5, 0, 0, tzinfo=UTC)

    tools(fake, clock=lambda: now).read_channel_history(SlackReadArgs(channel="atlas-dev", days=7), CTX)

    assert fake.method_calls("conversations.history")[0]["oldest"] == f"{datetime(2026, 11, 28, tzinfo=UTC).timestamp():.6f}"


def test_posting_notifies_no_one_and_is_found_again_by_its_ts() -> None:
    fake = FakeSlack()

    result = tools(fake).post_message(SlackPostArgs(channel="atlas-dev", text="Agenda <!channel> & @here: pricing"), CTX)

    sent = fake.posted[0]
    assert sent["text"] == "Agenda &lt;!channel&gt; &amp; @here: pricing"
    assert sent["parse"] == "none" and sent["link_names"] is False and sent["unfurl_links"] is False
    assert result.verified and result.output["ts"] == POST_TS
    assert result.output["permalink"] == f"https://agentos-test.slack.com/archives/{ATLAS_DEV}/p1764760000000300"


def test_a_post_missing_from_the_history_is_unverified_not_failed() -> None:
    fake = FakeSlack(lose_posts=True)

    result = tools(fake).post_message(SlackPostArgs(channel="atlas-dev", text="hello"), CTX)

    assert len(fake.posted) == 1
    assert not result.verified and "not found in the channel history" in result.verification


def test_a_post_whose_reply_was_lost_is_found_in_the_history_instead_of_failing() -> None:
    fake = FakeSlack(post_reply="timeout")

    result = tools(fake).post_message(SlackPostArgs(channel="atlas-dev", text="Agenda: pricing"), CTX)

    assert len(fake.posted) == 1
    assert result.verified and result.output["ts"] == POST_TS
    assert "reply was lost" in result.verification


def test_a_lost_reply_with_no_message_found_is_unverified_never_a_plain_failure() -> None:
    fake = FakeSlack(post_reply="timeout", lose_posts=True)

    result = tools(fake).post_message(SlackPostArgs(channel="atlas-dev", text="Agenda: pricing"), CTX)

    assert not result.verified and "may still have gone through" in result.verification


@pytest.mark.parametrize(("fake", "error_class"), [
    (FakeSlack(post_reply="connect_error"), "transient"),  # the request never reached Slack
    (FakeSlack(post_error="msg_too_long"), "validation"),  # Slack refused it
])
def test_a_post_slack_never_received_or_refused_is_a_plain_failure(fake: FakeSlack, error_class: str) -> None:
    with pytest.raises(ToolError) as caught:
        tools(fake).post_message(SlackPostArgs(channel="atlas-dev", text="hi"), CTX)

    assert caught.value.error_class == error_class
    assert fake.stored == []


def test_pasting_the_same_token_once_slack_accepts_it_again_clears_the_rejection() -> None:
    fake = FakeSlack(error="account_inactive")
    client = client_for(fake)
    with pytest.raises(ToolError):
        SlackTools(client).list_channels(SlackListChannelsArgs(), CTX)

    fake.error = None  # for example, a workspace admin reactivated the app
    client.whoami(token=TOKEN)

    assert client.ready() is True


def test_name_lookups_per_read_are_capped() -> None:
    fake = FakeSlack()
    fake.history = [{"ts": "1764756300.000200", "user": "U0SAM",
                     "text": " ".join(f"<@U{i:08d}>" for i in range(80))}]

    tools(fake).read_channel_history(SlackReadArgs(channel="atlas-dev"), CTX)

    assert len(fake.method_calls("users.info")) == 50


def test_a_channel_the_bot_is_not_in_gets_invite_guidance_and_nothing_is_posted() -> None:
    fake = FakeSlack()

    with pytest.raises(ToolError) as caught:
        tools(fake).post_message(SlackPostArgs(channel="#random", text="hi"), CTX)

    assert caught.value.error_class == "forbidden" and "/invite @agentos" in caught.value.message
    assert fake.posted == []


def test_a_channel_id_can_be_used_directly() -> None:
    fake = FakeSlack()

    result = tools(fake).read_channel_history(SlackReadArgs(channel=ATLAS_DEV), CTX)

    assert len(result.output) == 2
    assert fake.method_calls("conversations.list") == []


def test_unknown_channel_is_not_found() -> None:
    with pytest.raises(ToolError) as caught:
        tools(FakeSlack()).read_channel_history(SlackReadArgs(channel="general-chat"), CTX)

    assert caught.value.error_class == "not_found"


def test_list_channels_puts_the_bots_channels_first() -> None:
    result = tools(FakeSlack()).list_channels(SlackListChannelsArgs(), CTX)

    assert [c["name"] for c in result.output] == ["atlas-dev", "random"]
    assert result.output[0]["is_member"] is True
    assert "member of 1" in result.summary


def test_without_private_channel_scopes_public_channels_still_work() -> None:
    fake = FakeSlack(no_private_scopes=True)

    result = tools(fake).list_channels(SlackListChannelsArgs(), CTX)

    assert len(result.output) == 2
    assert [p["types"] for p in fake.method_calls("conversations.list")] == ["public_channel,private_channel",
                                                                           "public_channel"]


@pytest.mark.parametrize(("fake", "error_class", "transient"), [
    (FakeSlack(error="missing_scope"), "forbidden", False),
    (FakeSlack(error="channel_not_found"), "not_found", False),
    (FakeSlack(error="internal_error"), "transient", True),
    (FakeSlack(status=503), "transient", True),
])
def test_slack_errors_are_mapped(fake: FakeSlack, error_class: str, transient: bool) -> None:
    with pytest.raises(ToolError) as caught:
        tools(fake).list_channels(SlackListChannelsArgs(), CTX)

    assert caught.value.error_class == error_class and caught.value.transient is transient


def test_a_rejected_token_turns_the_connector_into_reconnect() -> None:
    client = client_for(FakeSlack(error="token_revoked"))

    with pytest.raises(ToolError) as caught:
        SlackTools(client).list_channels(SlackListChannelsArgs(), CTX)

    assert caught.value.error_class == "not_connected"
    assert client.token_state() == ("rejected", "token_revoked") and client.ready() is False


def test_a_wrong_candidate_token_does_not_disconnect_the_saved_one() -> None:
    client = client_for(FakeSlack())

    with pytest.raises(ToolError):
        client.whoami(token="xoxb-some-other-token")

    assert client.ready() is True


def test_a_read_waits_out_a_short_rate_limit_once() -> None:
    sleeps: list[float] = []
    fake = FakeSlack(rate_limited={"conversations.list": 1})

    result = SlackTools(client_for(fake, sleeps)).list_channels(SlackListChannelsArgs(), CTX)

    assert sleeps == [2] and len(result.output) == 2


def test_a_rate_limited_post_is_reported_and_never_repeated() -> None:
    sleeps: list[float] = []
    fake = FakeSlack(rate_limited={"chat.postMessage": 5})

    with pytest.raises(ToolError) as caught:
        SlackTools(client_for(fake, sleeps)).post_message(SlackPostArgs(channel="atlas-dev", text="hi"), CTX)

    assert caught.value.transient and sleeps == []
    assert len(fake.method_calls("chat.postMessage")) == 1


def test_without_a_token_it_is_not_connected() -> None:
    client = client_for(FakeSlack(), token=None)

    assert client.token_state() == ("missing", "")
    with pytest.raises(ToolError) as caught:
        SlackTools(client).list_channels(SlackListChannelsArgs(), CTX)
    assert caught.value.error_class == "not_connected"


def test_whoami_reports_the_workspace_and_any_missing_scopes() -> None:
    complete = client_for(FakeSlack()).whoami()
    partial = client_for(FakeSlack(scopes="channels:read,channels:history,chat:write")).whoami()

    assert (complete.team, complete.bot, complete.missing_scopes(), complete.private_channels) == (
        "AgentOS Test", "agentos", (), True)
    assert partial.missing_scopes() == ("users:read",) and partial.private_channels is False


def test_only_a_non_rotating_bot_token_is_accepted() -> None:
    assert token_problem("xoxb-1234-5678-abcdef") is None
    assert "not a bot token" in (token_problem("xoxp-1234-5678-abcdef") or "")
    assert "rotates" in (token_problem("xoxe.xoxb-1-abcdef") or "")


def test_revoke_reports_what_slack_confirmed() -> None:
    assert client_for(FakeSlack()).revoke() is True
    assert client_for(FakeSlack(error="internal_error")).revoke() is False
    assert client_for(FakeSlack(), token=None).revoke() is None
