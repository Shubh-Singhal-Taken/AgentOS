"""Web research connector (Tavily). Pages are fetched by Tavily's servers, never by this computer, so a planned URL
cannot reach the local network or the AgentOS backend. Only the search query or the URL is sent."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from agentos.catalog import WebFetchArgs, WebSearchArgs
from agentos.tools.base import ToolContext, ToolError, ToolResult

TAVILY_BASE_URL = "https://api.tavily.com"
KEY_NAME = "TAVILY_API_KEY"
REQUEST_TIMEOUT_S = 30
MAX_PAGE_CHARS = 20_000
MAX_SNIPPET_CHARS = 500


class TavilyClient:
    def __init__(self, read_key: Callable[[], str | None], *, transport: httpx.BaseTransport | None = None,
                 timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._read_key = read_key
        self._transport = transport
        self._timeout = timeout

    def ready(self) -> bool:
        return bool(self._read_key())

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        key = self._read_key()
        if not key:
            raise ToolError("not_connected", f"Web research needs a Tavily API key ({KEY_NAME} in backend/.env or Settings).")
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                response = client.post(f"{TAVILY_BASE_URL}{path}", json=body, headers={"Authorization": f"Bearer {key}"})
        except httpx.TimeoutException as exc:
            raise ToolError("transient", "Tavily did not answer in time.", transient=True) from exc
        except httpx.HTTPError as exc:
            raise ToolError("transient", f"Could not reach Tavily ({type(exc).__name__}).", transient=True) from exc
        status = response.status_code
        if status in (401, 403):
            raise ToolError("not_connected", "Tavily rejected the API key. Check TAVILY_API_KEY.")
        if status == 429 or status >= 500:
            raise ToolError("transient", f"Tavily is busy (HTTP {status}). Try again shortly.", transient=True)
        if status >= 400:
            raise ToolError("failed", f"Tavily refused the request (HTTP {status}).")
        return response.json()


class WebTools:
    def __init__(self, client: TavilyClient) -> None:
        self._client = client

    def search(self, args: WebSearchArgs, context: ToolContext) -> ToolResult:
        data = self._client.post("/search", {"query": args.query, "search_depth": "basic",
                                             "max_results": args.max_results})
        results = [{"title": r.get("title", ""), "url": r.get("url", ""),
                    "snippet": (r.get("content") or "")[:MAX_SNIPPET_CHARS]} for r in data.get("results", [])]
        return ToolResult(results, f"Found {len(results)} web result(s) for “{args.query}”.")

    def fetch(self, args: WebFetchArgs, context: ToolContext) -> ToolResult:
        data = self._client.post("/extract", {"urls": [args.url], "extract_depth": "basic", "format": "markdown"})
        results = data.get("results") or []
        if not results:
            failed = (data.get("failed_results") or [{}])[0].get("error", "no content returned")
            raise ToolError("failed", f"Could not read {args.url}: {failed}.")
        text = results[0].get("raw_content") or ""
        output = {"url": args.url, "text": text[:MAX_PAGE_CHARS], "truncated": len(text) > MAX_PAGE_CHARS}
        return ToolResult(output, f"Read {args.url} ({len(text):,} characters).")
