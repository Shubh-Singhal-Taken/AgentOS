"""GitHub connector and device sign-in against a fake GitHub (httpx.MockTransport). Nothing is sent to GitHub."""
import json
from typing import Any

import httpx
import pytest

from agentos.catalog import GitHubCreateIssueArgs, GitHubRepoListArgs
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.github import DeviceSignIn, GitHubClient, GitHubTools

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
TOKEN = "gho_synthetic_test_token"
REPO = "atlas-test/atlas"


class FakeGitHub:
    def __init__(self, *, status: int = 200, headers: dict[str, str] | None = None, lose_issue: bool = False,
                 connect_error: bool = False) -> None:
        self.status, self.headers = status, headers or {}
        self.lose_issue, self.connect_error = lose_issue, connect_error
        self.created: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.connect_error:
            raise httpx.ConnectError("refused", request=request)
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        if self.status != 200:
            return httpx.Response(self.status, headers=self.headers, json={"message": "nope"})
        path = request.url.path
        if path == f"/repos/{REPO}/issues" and request.method == "GET":
            return httpx.Response(200, json=[
                {"number": 7, "title": "Pricing page copy", "state": "open", "user": {"login": "sam"},
                 "labels": [{"name": "design"}], "html_url": "https://github.com/x/7", "updated_at": "2026-12-05T10:00:00Z"},
                {"number": 8, "title": "A pull request", "pull_request": {}, "user": {"login": "alex"}}])
        if path == f"/repos/{REPO}/issues" and request.method == "POST":
            body = json.loads(request.content)
            self.created.append(body)
            return httpx.Response(201, json={"number": 9, "html_url": "https://github.com/x/9", "title": body["title"]})
        if path == f"/repos/{REPO}/issues/9":
            title = "something else" if self.lose_issue else self.created[-1]["title"]
            return httpx.Response(200, json={"number": 9, "title": title, "body": self.created[-1]["body"]})
        if path == f"/repos/{REPO}/pulls":
            return httpx.Response(200, json=[{"number": 8, "title": "Export", "state": "open", "draft": True,
                                              "user": {"login": "alex"}, "html_url": "https://github.com/x/8",
                                               "updated_at": "2026-12-05T11:00:00Z"}])
        return httpx.Response(404, json={"message": "Not Found"})


def tools(fake: FakeGitHub) -> GitHubTools:
    return GitHubTools(GitHubClient(lambda: TOKEN, transport=httpx.MockTransport(fake)))


def test_issues_are_listed_without_pull_requests() -> None:
    result = tools(FakeGitHub()).list_issues(GitHubRepoListArgs(repo=REPO), CTX)

    assert [i["number"] for i in result.output] == [7]
    assert result.output[0]["author"] == "sam" and result.output[0]["labels"] == ["design"]


def test_pull_requests_are_listed() -> None:
    result = tools(FakeGitHub()).list_pull_requests(GitHubRepoListArgs(repo=REPO, state="all"), CTX)

    assert result.output[0]["draft"] is True and result.output[0]["number"] == 8


def test_a_created_issue_is_read_back() -> None:
    fake = FakeGitHub()

    result = tools(fake).create_issue(GitHubCreateIssueArgs(repo=REPO, title="Atlas sync agenda", body="1. Pricing"), CTX)

    assert fake.created == [{"title": "Atlas sync agenda", "body": "1. Pricing"}]
    assert result.verified and result.output == {"number": 9, "url": "https://github.com/x/9"}


def test_an_issue_that_reads_back_differently_is_unverified_not_failed() -> None:
    result = tools(FakeGitHub(lose_issue=True)).create_issue(GitHubCreateIssueArgs(repo=REPO, title="T"), CTX)

    assert not result.verified and "could not be read back" in result.verification


@pytest.mark.parametrize(("fake", "error_class", "maybe_sent"), [
    (FakeGitHub(status=401), "not_connected", None),
    (FakeGitHub(status=403, headers={"x-ratelimit-remaining": "0"}), "transient", False),
    (FakeGitHub(status=403), "forbidden", None),
    (FakeGitHub(status=404), "not_found", None),
    (FakeGitHub(connect_error=True), "transient", False),
])
def test_errors_are_mapped(fake: FakeGitHub, error_class: str, maybe_sent: bool | None) -> None:
    with pytest.raises(ToolError) as caught:
        tools(fake).create_issue(GitHubCreateIssueArgs(repo=REPO, title="T"), CTX)

    assert caught.value.error_class == error_class and caught.value.maybe_sent is maybe_sent


def test_a_repository_name_must_be_owner_slash_name() -> None:
    with pytest.raises(ValueError):
        GitHubRepoListArgs(repo="../../etc")


class FakeDeviceFlow:
    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = answers
        self.polls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/device/code":
            return httpx.Response(200, json={"device_code": "dev-1", "user_code": "ABCD-1234", "expires_in": 900,
                                             "verification_uri": "https://github.com/login/device", "interval": 5})
        self.polls += 1
        return httpx.Response(200, json=self.answers.pop(0))


def sign_in(fake: FakeDeviceFlow, saved: list[str], client_id: str | None = "Iv1.synthetic",
            sleeps: list[float] | None = None) -> DeviceSignIn:
    clock = iter(range(0, 10_000, 5))
    return DeviceSignIn(lambda: client_id, saved.append, transport=httpx.MockTransport(fake),
                        clock=lambda: float(next(clock)), sleep=(sleeps if sleeps is not None else []).append)


def test_device_sign_in_waits_slows_down_and_saves_the_token() -> None:
    saved: list[str] = []
    sleeps: list[float] = []
    fake = FakeDeviceFlow([{"error": "authorization_pending"}, {"error": "slow_down"}, {"access_token": TOKEN}])
    flow = sign_in(fake, saved, sleeps=sleeps)

    code = flow.start(background=False)

    assert code == {"user_code": "ABCD-1234", "verification_uri": "https://github.com/login/device"}
    assert saved == [TOKEN] and sleeps == [5, 5, 10]
    assert flow.status() == {"waiting": False, "user_code": None, "verification_uri": None, "error": None}


def test_a_declined_sign_in_reports_why_and_saves_nothing() -> None:
    saved: list[str] = []
    flow = sign_in(FakeDeviceFlow([{"error": "access_denied"}]), saved)

    flow.start(background=False)

    assert saved == [] and flow.status()["error"] == "You declined the sign-in on GitHub."


def test_sign_in_needs_a_client_id() -> None:
    with pytest.raises(ValueError):
        sign_in(FakeDeviceFlow([]), [], client_id=None).start(background=False)


def test_cancel_during_token_exchange_cannot_restore_a_disconnected_account():
    saved = []
    def exchange(request):
        if request.url.path.endswith("/code"):
            return FakeDeviceFlow([])(request)
        flow.cancel()
        return httpx.Response(200, json={"access_token": TOKEN})
    flow = DeviceSignIn(lambda: "client", saved.append, transport=httpx.MockTransport(exchange), sleep=lambda _: None)
    flow.start(background=False)
    assert saved == []


def test_invalid_response_to_issue_create_reports_uncertain_delivery():
    client = GitHubClient(lambda: TOKEN, transport=httpx.MockTransport(lambda _: httpx.Response(201, text="")))
    with pytest.raises(ToolError) as caught:
        GitHubTools(client).create_issue(GitHubCreateIssueArgs(repo=REPO, title="T"), CTX)
    assert caught.value.maybe_sent


def test_rate_limit_waits_until_retry_after_before_another_request():
    calls = []
    def limited(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "60"})
    client = GitHubClient(lambda: TOKEN, transport=httpx.MockTransport(limited))
    for _ in range(2):
        with pytest.raises(ToolError):
            client.request("GET", "/user")
    assert len(calls) == 1
