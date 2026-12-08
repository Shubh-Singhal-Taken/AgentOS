"""GitHub connector (OAuth device flow, REST API): list issues and pull requests, create an issue.

Sign-in uses GitHub's device flow with the user's own OAuth App client ID (GITHUB_CLIENT_ID; the device flow needs no
client secret): AgentOS shows a short code, the person enters it at github.com/login/device, and the token goes to
Windows Credential Manager. It asks only for the public_repo scope. Created issues are read back to verify them.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from agentos.catalog import GitHubCreateIssueArgs, GitHubRepoListArgs
from agentos.tools.base import ToolContext, ToolError, ToolResult

API = "https://api.github.com"
DEVICE_CODE_URL = "https://github.com/login/device/code"
TOKEN_URL = "https://github.com/login/oauth/access_token"
KEY_NAME = "GITHUB_TOKEN"
CLIENT_ID_KEY = "GITHUB_CLIENT_ID"
SCOPE = "public_repo"
API_VERSION = "2022-11-28"
REQUEST_TIMEOUT_S = 20
DEFAULT_POLL_S = 5
SLOW_DOWN_S = 5
DEVICE_ERRORS = {"access_denied": "You declined the sign-in on GitHub.",
                 "expired_token": "The code expired. Start the GitHub sign-in again."}


def _message(response: httpx.Response) -> str:
    try:
        return str(response.json().get("message", ""))[:200]
    except (ValueError, AttributeError):
        return ""


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    if status == 401:
        raise ToolError("not_connected", "GitHub rejected the sign-in. Reconnect GitHub in Integrations.")
    limited = status == 429 or response.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in _message(
        response).lower()
    if status in (403, 429) and limited:  # refused before it ran
        raise ToolError("transient", "GitHub's rate limit was reached. Try again later.", transient=True,
                        maybe_sent=False)
    if status == 403:
        raise ToolError("forbidden", "GitHub does not allow this with the access AgentOS has (public repositories).")
    if status == 404:
        raise ToolError("not_found", "GitHub could not find that repository. AgentOS can use public repositories only.")
    if status == 410:
        raise ToolError("not_found", "Issues are turned off in that repository.")
    if status == 422:
        raise ToolError("validation", "GitHub refused the issue or repository details.")
    if status >= 500:
        raise ToolError("transient", f"GitHub is busy (HTTP {status}). Try again shortly.", transient=True)
    raise ToolError("failed", f"GitHub refused the request (HTTP {status}).")


def _send(transport: httpx.BaseTransport | None, timeout: float, method: str, url: str, **kwargs: Any) -> httpx.Response:
    try:
        with httpx.Client(transport=transport, timeout=timeout) as client:
            return client.request(method, url, **kwargs)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # never reached GitHub
        raise ToolError("transient", f"Could not reach GitHub ({type(exc).__name__}).", transient=True,
                        maybe_sent=False) from exc
    except httpx.TimeoutException as exc:
        raise ToolError("transient", "GitHub did not answer in time.", transient=True) from exc
    except httpx.HTTPError as exc:
        raise ToolError("transient", f"The connection to GitHub broke ({type(exc).__name__}).", transient=True) from exc


class GitHubClient:
    def __init__(self, read_token: Callable[[], str | None], *, transport: httpx.BaseTransport | None = None,
                 timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._read_token = read_token
        self._transport = transport
        self._timeout = timeout
        self._retry_at = 0.0
        self._rate_lock = threading.Lock()

    def ready(self) -> bool:
        return bool(self._read_token())

    def request(self, method: str, path: str, *, params: Mapping[str, Any] | None = None,
                json: Mapping[str, Any] | None = None, token: str | None = None) -> Any:
        token = token or self._read_token()
        if not token:
            raise ToolError("not_connected", "GitHub is not connected. Sign in to GitHub in Integrations.")
        with self._rate_lock:
            if time.monotonic() < self._retry_at:
                raise ToolError("transient", "GitHub's rate limit is still in effect.", transient=True, maybe_sent=False)
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": API_VERSION, "User-Agent": "AgentOS"}
        response = _send(self._transport, self._timeout, method, f"{API}{path}", headers=headers,
                         params=dict(params or {}), json=dict(json) if json is not None else None)
        if response.status_code in (403, 429) and (response.status_code == 429 or
                response.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in _message(response).lower()):
            try:
                delay = max(float(response.headers.get("retry-after", "0")),
                            float(response.headers.get("x-ratelimit-reset", "0")) - time.time(), 1)
            except ValueError:
                delay = 60
            with self._rate_lock:
                self._retry_at = max(self._retry_at, time.monotonic() + delay)
        _raise_for_status(response)
        try:
            return response.json()
        except ValueError as exc:
            raise ToolError("transient", "GitHub returned an unreadable response.", transient=True,
                            maybe_sent=method == "POST") from exc

    def whoami(self, token: str | None = None) -> str:
        return str((self.request("GET", "/user", token=token) or {}).get("login", ""))


@dataclass(frozen=True)
class DeviceCode:
    device_code: str
    user_code: str
    verification_uri: str
    expires_at: float
    interval: int


class DeviceSignIn:
    """One GitHub device-flow sign-in at a time. start() returns the code to show; a background thread polls GitHub
    until the person approves, declines or the code expires, then saves the token through save_token."""

    def __init__(self, read_client_id: Callable[[], str | None], save_token: Callable[[str], None], *,
                 transport: httpx.BaseTransport | None = None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._read_client_id = read_client_id
        self._save_token = save_token
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._timeout = timeout
        self._lock = threading.Lock()
        self._pending: DeviceCode | None = None
        self._error: str | None = None

    def configured(self) -> bool:
        return bool(self._read_client_id())

    def start(self, *, background: bool = True) -> dict[str, Any]:
        client_id = self._read_client_id()
        if not client_id:
            raise ValueError(f"Set {CLIENT_ID_KEY} (the client ID of your GitHub OAuth App with Device Flow enabled) "
                             "in Settings → Keys or backend/.env first.")
        data = self._post(DEVICE_CODE_URL, {"client_id": client_id, "scope": SCOPE})
        if "device_code" not in data:
            raise ToolError("failed", f"GitHub refused the sign-in request ({data.get('error', 'unknown error')}).")
        code = DeviceCode(str(data["device_code"]), str(data["user_code"]), str(data["verification_uri"]),
                          self._clock() + int(data.get("expires_in", 900)), int(data.get("interval", DEFAULT_POLL_S)))
        with self._lock:
            self._pending, self._error = code, None
        if background:
            threading.Thread(target=self._poll, args=(client_id, code), daemon=True).start()
        else:
            self._poll(client_id, code)
        return {"user_code": code.user_code, "verification_uri": code.verification_uri}

    def status(self) -> dict[str, Any]:
        with self._lock:
            pending, error = self._pending, self._error
        if pending is not None:
            return {"waiting": True, "user_code": pending.user_code, "verification_uri": pending.verification_uri,
                    "error": None}
        return {"waiting": False, "user_code": None, "verification_uri": None, "error": error}

    def cancel(self) -> None:
        with self._lock:
            self._pending, self._error = None, None

    def _poll(self, client_id: str, code: DeviceCode) -> None:
        interval = code.interval
        form = {"client_id": client_id, "device_code": code.device_code,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}
        while self._clock() < code.expires_at:
            self._sleep(interval)
            with self._lock:
                if self._pending is not code:
                    return  # cancelled or replaced by a newer sign-in
            try:
                data = self._post(TOKEN_URL, form)
            except ToolError as exc:
                if exc.transient:
                    continue
                self._finish(code, exc.message)
                return
            error = str(data.get("error") or "")
            if error == "authorization_pending":
                continue
            if error == "slow_down":
                interval += SLOW_DOWN_S
                continue
            token = data.get("access_token")
            if token:
                self._store(code, str(token))
                return
            self._finish(code, DEVICE_ERRORS.get(error, f"GitHub sign-in failed ({error or 'no token'})."))
            return
        self._finish(code, DEVICE_ERRORS["expired_token"])

    def _store(self, code: DeviceCode, token: str) -> None:
        with self._lock:
            if self._pending is not code:
                return
            try:
                self._save_token(token)
                self._error = None
            except Exception:
                self._error = "Windows Credential Manager could not save the GitHub sign-in. Try again."
            self._pending = None

    def _finish(self, code: DeviceCode, error: str | None) -> None:
        with self._lock:
            if self._pending is code:
                self._pending, self._error = None, error

    def _post(self, url: str, form: Mapping[str, str]) -> dict[str, Any]:
        response = _send(self._transport, self._timeout, "POST", url, data=dict(form),
                         headers={"Accept": "application/json", "User-Agent": "AgentOS"})
        if response.status_code >= 500:
            raise ToolError("transient", f"GitHub is busy (HTTP {response.status_code}).", transient=True)
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("failed", "GitHub sent an answer AgentOS could not read.") from exc
        return data if isinstance(data, dict) else {}


def _reason(exc: Exception) -> str:
    return exc.message if isinstance(exc, ToolError) else type(exc).__name__


class GitHubTools:
    def __init__(self, client: GitHubClient) -> None:
        self._client = client

    def _list(self, path: str, args: GitHubRepoListArgs) -> list[dict[str, Any]]:
        data = self._client.request("GET", path, params={"state": args.state, "per_page": args.limit,
                                                          "sort": "updated", "direction": "desc"})
        return [item for item in data or [] if isinstance(item, dict)]

    def list_issues(self, args: GitHubRepoListArgs, context: ToolContext) -> ToolResult:
        issues = [i for i in self._list(f"/repos/{args.repo}/issues", args) if "pull_request" not in i]
        items = [{"number": i.get("number"), "title": i.get("title", ""), "state": i.get("state", ""),
                  "author": (i.get("user") or {}).get("login", ""),
                  "labels": [label.get("name", "") for label in i.get("labels") or [] if isinstance(label, dict)],
                  "url": i.get("html_url", ""), "updated_at": i.get("updated_at", "")} for i in issues][:args.limit]
        return ToolResult(items, f"Found {len(items)} {args.state} issue(s) in {args.repo}.")

    def list_pull_requests(self, args: GitHubRepoListArgs, context: ToolContext) -> ToolResult:
        items = [{"number": p.get("number"), "title": p.get("title", ""), "state": p.get("state", ""),
                  "author": (p.get("user") or {}).get("login", ""), "draft": bool(p.get("draft")),
                  "url": p.get("html_url", ""), "updated_at": p.get("updated_at", "")}
                 for p in self._list(f"/repos/{args.repo}/pulls", args)][:args.limit]
        return ToolResult(items, f"Found {len(items)} {args.state} pull request(s) in {args.repo}.")

    def recover_issue(self, args: GitHubCreateIssueArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: find an issue with exactly this title opened by the signed-in account since the earlier attempt
        began. Never creates one."""
        if not context.attempt_started_at:
            return None
        login = self._client.whoami()
        found = self._client.request("GET", f"/repos/{args.repo}/issues", params={
            "creator": login, "state": "all", "since": context.attempt_started_at, "sort": "created",
            "direction": "desc", "per_page": 30}) or []
        match = next((i for i in found if isinstance(i, dict) and "pull_request" not in i
                      and i.get("title") == args.title and type(i.get("number")) is int), None)
        if match is None:
            return None
        return ToolResult({"number": match["number"], "url": str(match.get("html_url", ""))},
                          f"Issue #{match['number']} had already been created in {args.repo}.",
                          verification=f"Found the earlier issue #{match['number']} in {args.repo}.")

    def create_issue(self, args: GitHubCreateIssueArgs, context: ToolContext) -> ToolResult:
        created = self._client.request("POST", f"/repos/{args.repo}/issues",
                                       json={"title": args.title, "body": args.body}) or {}
        if not isinstance(created, dict) or type(created.get("number")) is not int:
            raise ToolError("transient", "GitHub did not return an issue number.", transient=True, maybe_sent=True)
        number, url = created["number"], str(created.get("html_url", ""))
        try:  # the issue already exists: a failing check must not look like a failed create (no duplicates)
            check, problem = (self._client.request("GET", f"/repos/{args.repo}/issues/{number}") or {}), ""
        except Exception as exc:  # noqa: BLE001 - reported as "not checked", never raised
            check, problem = {}, f" (the check failed: {_reason(exc)})"
        verified = (isinstance(check, dict) and check.get("number") == number and check.get("title") == args.title
                    and (check.get("body") or "") == args.body)
        verification = (f"Read issue #{number} back from {args.repo}." if verified
                        else f"The issue was created in {args.repo} but could not be read back{problem}.")
        return ToolResult({"number": number, "url": url}, f"Created issue #{number} in {args.repo}.",
                          verified=verified, verification=verification)
