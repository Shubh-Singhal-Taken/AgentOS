"""Web research connector (Tavily) with a mocked HTTP transport: no real network calls."""
import json

import httpx
import pytest

from agentos.catalog import WebFetchArgs, WebSearchArgs
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.web import TavilyClient, WebTools

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)


def tools(handler, key: str | None = "tvly-test") -> WebTools:
    client = TavilyClient(lambda: key, transport=httpx.MockTransport(handler))
    return WebTools(client)


def test_search_returns_titles_urls_and_snippets() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": [{"title": "Atlas", "url": "https://example.com/a", "content": "News"}]})

    result = tools(handler).search(WebSearchArgs(query="project atlas", max_results=3), CTX)

    assert seen["auth"] == "Bearer tvly-test"
    assert seen["body"]["max_results"] == 3
    assert result.output == [{"title": "Atlas", "url": "https://example.com/a", "snippet": "News"}]


def test_missing_key_is_reported_as_not_connected() -> None:
    with pytest.raises(ToolError) as caught:
        tools(lambda r: httpx.Response(200, json={}), key=None).search(WebSearchArgs(query="x"), CTX)
    assert caught.value.error_class == "not_connected"


def test_rate_limit_is_transient() -> None:
    with pytest.raises(ToolError) as caught:
        tools(lambda r: httpx.Response(429, json={})).search(WebSearchArgs(query="x"), CTX)
    assert caught.value.transient is True


def test_rejected_key_is_not_connected() -> None:
    with pytest.raises(ToolError) as caught:
        tools(lambda r: httpx.Response(401, json={})).search(WebSearchArgs(query="x"), CTX)
    assert caught.value.error_class == "not_connected"


def test_fetch_returns_page_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [{"url": "https://example.com/a", "raw_content": "# Title\nBody"}],
                                         "failed_results": []})

    result = tools(handler).fetch(WebFetchArgs(url="https://example.com/a"), CTX)

    assert result.output["text"] == "# Title\nBody"


def test_fetch_failure_is_an_honest_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [], "failed_results": [{"url": "https://x.test", "error": "Failed"}]})

    with pytest.raises(ToolError) as caught:
        tools(handler).fetch(WebFetchArgs(url="https://x.test"), CTX)
    assert caught.value.error_class == "failed"
