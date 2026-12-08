"""Discord connector against a fake Discord API (httpx.MockTransport). Nothing is sent to Discord."""
import json
from typing import Any

import httpx
import pytest

from agentos.catalog import DiscordPostArgs, DiscordReadArgs
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.discord import DiscordClient, DiscordTools

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
TOKEN = "synthetic-bot-token"
ATLAS_DEV = "111111111111111111"


class FakeDiscord:
    def __init__(self, *, second_server_has_atlas_dev: bool = False, status: int = 200) -> None:
        self.status = status
        self.posted: list[dict[str, Any]] = []
        self.channels = {"g1": [{"id": ATLAS_DEV, "name": "atlas-dev", "type": 0},
                                {"id": "222222222222222222", "name": "voice", "type": 2}]}
        if second_server_has_atlas_dev:
            self.channels["g2"] = [{"id": "333333333333333333", "name": "atlas-dev", "type": 0}]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"Bot {TOKEN}"
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "nope"})
        path = request.url.path.removeprefix("/api/v10")
        if path == "/users/@me/guilds":
            return httpx.Response(200, json=[{"id": g, "name": f"Server {g}"} for g in self.channels])
        if path.startswith("/guilds/") and path.endswith("/channels"):
            return httpx.Response(200, json=self.channels[path.split("/")[2]])
        if path == f"/channels/{ATLAS_DEV}/messages" and request.method == "GET":
            return httpx.Response(200, json=[  # Discord returns newest first
                {"id": "2", "content": "Pricing page is ready", "timestamp": "2026-12-03T10:05:00Z",
                 "author": {"username": "sam", "global_name": "Sam"}},
                {"id": "1", "content": "Export slipped a week", "timestamp": "2026-12-03T09:00:00Z",
                 "author": {"username": "alex", "global_name": None}},
            ])
        if path == f"/channels/{ATLAS_DEV}/messages" and request.method == "POST":
            body = json.loads(request.content)
            self.posted.append(body)
            return httpx.Response(200, json={"id": "999", "content": body["content"]})
        if path == f"/channels/{ATLAS_DEV}/messages/999":
            return httpx.Response(200, json={"id": "999", "content": self.posted[-1]["content"]})
        if path == f"/channels/{ATLAS_DEV}":
            return httpx.Response(200, json={"id": ATLAS_DEV, "name": "atlas-dev", "type": 0})
        return httpx.Response(404, json={"message": "Unknown"})


def tools(fake: FakeDiscord) -> DiscordTools:
    return DiscordTools(DiscordClient(lambda: TOKEN, transport=httpx.MockTransport(fake)))


def test_reads_a_channel_by_name_oldest_first() -> None:
    result = tools(FakeDiscord()).read_channel(DiscordReadArgs(channel="#atlas-dev", limit=10), CTX)

    assert [m["content"] for m in result.output] == ["Export slipped a week", "Pricing page is ready"]
    assert result.output[0]["author"] == "alex" and result.output[1]["author"] == "Sam"


def test_posting_never_pings_anyone_and_is_read_back() -> None:
    fake = FakeDiscord()

    result = tools(fake).post_message(DiscordPostArgs(channel="atlas-dev", content="Agenda: pricing, launch"), CTX)

    assert fake.posted == [{"content": "Agenda: pricing, launch", "allowed_mentions": {"parse": []}}]
    assert result.verified and result.output["message_id"] == "999"


def test_a_channel_id_can_be_used_directly() -> None:
    result = tools(FakeDiscord()).read_channel(DiscordReadArgs(channel=ATLAS_DEV), CTX)

    assert len(result.output) == 2


def test_a_name_in_two_servers_asks_for_the_channel_id() -> None:
    with pytest.raises(ToolError) as caught:
        tools(FakeDiscord(second_server_has_atlas_dev=True)).read_channel(DiscordReadArgs(channel="atlas-dev"), CTX)

    assert caught.value.error_class == "validation" and "channel ID" in caught.value.message


def test_unknown_channel_is_not_found() -> None:
    with pytest.raises(ToolError) as caught:
        tools(FakeDiscord()).read_channel(DiscordReadArgs(channel="random"), CTX)

    assert caught.value.error_class == "not_found"


@pytest.mark.parametrize(("status", "error_class", "transient"),
                         [(401, "not_connected", False), (403, "forbidden", False), (429, "transient", True),
                          (502, "transient", True)])
def test_http_errors_are_mapped(status: int, error_class: str, transient: bool) -> None:
    with pytest.raises(ToolError) as caught:
        tools(FakeDiscord(status=status)).read_channel(DiscordReadArgs(channel="atlas-dev"), CTX)

    assert caught.value.error_class == error_class and caught.value.transient is transient


def test_without_a_token_it_is_not_connected() -> None:
    client = DiscordClient(lambda: None, transport=httpx.MockTransport(FakeDiscord()))

    assert client.ready() is False
    with pytest.raises(ToolError) as caught:
        DiscordTools(client).read_channel(DiscordReadArgs(channel="atlas-dev"), CTX)
    assert caught.value.error_class == "not_connected"
