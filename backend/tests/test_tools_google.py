"""Gmail and Calendar tools against a fake Google API (httpx.MockTransport), plus Google sign-in state handling.
Nothing is sent to Google; no real token is used."""
import base64
import email
import json
from datetime import UTC, datetime, timedelta, timezone
from email import policy
from pathlib import Path
from typing import Any

import httpx
import pytest

from agentos.catalog import (CalendarCreateEventArgs, CalendarFreeBusyArgs, GmailComposeArgs, GmailReadArgs,
                             GmailSearchArgs)
from agentos.db import Database
from agentos.tools.base import ToolContext, ToolError
from agentos.tools.google import CalendarTools, GmailTools, GoogleApi, free_slots
from agentos.tools.google_auth import GoogleAuth, SignInExpired, load_client

CTX = ToolContext(run_id="r" * 32, step_key="S1", profile_id="p" * 32)
IST = timezone(timedelta(hours=5, minutes=30))
MONDAY = datetime(2026, 12, 7, 9, 0, tzinfo=IST)


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


class FakeGoogle:
    def __init__(self, *, sent_label: str = "SENT") -> None:
        self.sent_label = sent_label
        self.requests: list[httpx.Request] = []
        self.unauthorized_once = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.unauthorized_once:
            self.unauthorized_once = False
            return httpx.Response(401, json={"error": {"message": "expired"}})
        path, method = request.url.path, request.method
        if path.endswith("/users/me/messages") and method == "GET":
            return httpx.Response(200, json={"messages": [{"id": "m1"}, {"id": "m2"}]})
        if path.endswith("/users/me/messages/m1") or path.endswith("/users/me/messages/m2"):
            ident = path.rsplit("/", 1)[1]
            return httpx.Response(200, json={
                "id": ident, "snippet": f"snippet {ident}", "labelIds": ["INBOX"],
                "payload": {"mimeType": "multipart/alternative",
                            "headers": [{"name": "From", "value": "client@example.com"},
                                        {"name": "Subject", "value": f"Subject {ident}"},
                                        {"name": "Date", "value": "Mon, 30 Nov 2026 10:00:00 +0000"}],
                            "parts": [{"mimeType": "text/plain", "body": {"data": b64(f"Body of {ident}")}},
                                      {"mimeType": "text/html", "body": {"data": b64("<p>html</p>")}}]}})
        if path.endswith("/users/me/messages/send"):
            return httpx.Response(200, json={"id": "sent1", "threadId": "t1"})
        if path.endswith("/users/me/messages/sent1"):
            return httpx.Response(200, json={"id": "sent1", "labelIds": [self.sent_label],
                                             "payload": {"headers": [{"name": "Subject", "value": "Atlas agenda"}]}})
        if path.endswith("/users/me/drafts") and method == "POST":
            return httpx.Response(200, json={"id": "d1", "message": {"id": "dm1"}})
        if path.endswith("/users/me/drafts/d1"):
            return httpx.Response(200, json={"id": "d1", "message": {"id": "dm1"}})
        if path.endswith("/freeBusy"):
            return httpx.Response(200, json={"calendars": {
                "primary": {"busy": [{"start": "2026-12-07T03:30:00Z", "end": "2026-12-07T04:30:00Z"}]},
                "alex@example.com": {"busy": [{"start": "2026-12-07T05:00:00Z", "end": "2026-12-07T05:30:00Z"}]},
                "sam@example.com": {"errors": [{"domain": "global", "reason": "notFound"}], "busy": []}}})
        if path.endswith("/calendars/primary/events") and method == "POST":
            body = json.loads(request.content)
            return httpx.Response(200, json={"id": "e1", "htmlLink": "https://calendar.google.com/e1", **body})
        if path.endswith("/calendars/primary/events/e1"):
            return httpx.Response(200, json={"id": "e1", "status": "confirmed",
                                             "start": {"dateTime": "2026-12-07T10:00:00+05:30"},
                                             "end": {"dateTime": "2026-12-07T10:30:00+05:30"}})
        return httpx.Response(404, json={"error": {"message": "not found"}})


def api(fake: FakeGoogle, forgotten: list[int] | None = None) -> GoogleApi:
    sink = forgotten if forgotten is not None else []
    return GoogleApi(lambda: "synthetic-access-token", on_unauthorized=lambda: sink.append(1),
                     transport=httpx.MockTransport(fake))


def compose(**overrides: Any) -> GmailComposeArgs:
    values = {"to": ["alex@example.com"], "subject": "Atlas agenda", "body": "1. Pricing\n2. Launch"}
    return GmailComposeArgs(**(values | overrides))


def test_gmail_search_returns_headers_and_snippets() -> None:
    result = GmailTools(api(FakeGoogle())).search(GmailSearchArgs(query="from:client newer_than:7d"), CTX)

    assert [m["subject"] for m in result.output] == ["Subject m1", "Subject m2"]
    assert result.output[0]["from"] == "client@example.com" and result.output[0]["snippet"] == "snippet m1"


def test_gmail_read_prefers_the_plain_text_body() -> None:
    result = GmailTools(api(FakeGoogle())).read(GmailReadArgs(message_id="m1"), CTX)

    assert result.output["text"] == "Body of m1"


def test_gmail_send_posts_the_exact_message_and_verifies_it_was_sent() -> None:
    fake = FakeGoogle()

    result = GmailTools(api(fake)).send(compose(cc=["sam@example.com"]), CTX)

    post = next(r for r in fake.requests if r.url.path.endswith("/messages/send"))
    raw = json.loads(post.content)["raw"]
    message = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=policy.default)
    assert message["To"] == "alex@example.com" and message["Cc"] == "sam@example.com"
    assert message["Subject"] == "Atlas agenda" and "1. Pricing" in message.get_content()
    assert result.verified and result.output == {"message_id": "sent1", "thread_id": "t1"}


def test_an_unconfirmed_send_is_not_reported_as_verified() -> None:
    result = GmailTools(api(FakeGoogle(sent_label="DRAFT"))).send(compose(), CTX)

    assert result.verified is False


def test_line_breaks_in_the_subject_are_refused() -> None:
    with pytest.raises(ToolError) as caught:
        GmailTools(api(FakeGoogle())).send(compose(subject="Hi\nBcc: everyone@example.com"), CTX)

    assert caught.value.error_class == "validation"


def test_gmail_draft_is_read_back() -> None:
    result = GmailTools(api(FakeGoogle())).draft(compose(), CTX)

    assert result.verified and result.output == {"draft_id": "d1", "message_id": "dm1"}


def test_free_slots_skip_busy_times_weekends_and_hours_outside_9_to_6() -> None:
    busy = [(MONDAY, MONDAY + timedelta(hours=1))]

    slots = free_slots(busy, MONDAY - timedelta(hours=2), MONDAY + timedelta(days=6), 60, limit=20)

    assert slots[0] == (MONDAY + timedelta(hours=1), MONDAY + timedelta(hours=2))
    assert all(start.weekday() < 5 for start, _ in slots)
    assert all(9 <= start.hour and end.hour <= 18 for start, end in slots)


def test_freebusy_reports_slots_and_calendars_it_cannot_see() -> None:
    args = CalendarFreeBusyArgs(attendees=["alex@example.com", "sam@example.com"], time_min=MONDAY,
                                time_max=MONDAY + timedelta(hours=3), duration_minutes=30)

    result = CalendarTools(api(FakeGoogle()), zone=lambda: IST).freebusy(args, CTX)

    starts = [slot["start"] for slot in result.output["slots"]]
    assert "2026-12-07T09:00:00+05:30" not in starts  # the user's own calendar is busy 09:00-10:00
    assert "2026-12-07T10:30:00+05:30" not in starts  # Alex is busy 10:30-11:00
    assert "2026-12-07T10:00:00+05:30" in starts
    assert result.output["unknown"] == ["sam@example.com"]


def test_working_hours_are_the_users_not_the_models_time_zone() -> None:
    utc_window = CalendarFreeBusyArgs(attendees=["alex@example.com"], time_min=datetime(2026, 12, 7, 0, 0, tzinfo=UTC),
                                      time_max=datetime(2026, 12, 7, 23, 0, tzinfo=UTC), duration_minutes=30)

    result = CalendarTools(api(FakeGoogle()), zone=lambda: IST).freebusy(utc_window, CTX)

    first = datetime.fromisoformat(result.output["slots"][0]["start"])
    assert first.utcoffset() == timedelta(hours=5, minutes=30) and first.hour >= 9


def test_a_missing_attendee_calendar_is_reported_not_assumed_free() -> None:
    args = CalendarFreeBusyArgs(attendees=["nobody@example.com"], time_min=MONDAY,
                                time_max=MONDAY + timedelta(hours=3), duration_minutes=30)

    result = CalendarTools(api(FakeGoogle()), zone=lambda: IST).freebusy(args, CTX)

    assert result.output["unknown"] == ["nobody@example.com"]


def test_freebusy_fails_if_the_users_own_calendar_is_unreadable() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"calendars": {"primary": {"errors": [{"reason": "backendError"}]}}})

    args = CalendarFreeBusyArgs(attendees=["alex@example.com"], time_min=MONDAY,
                                time_max=MONDAY + timedelta(hours=3), duration_minutes=30)
    with pytest.raises(ToolError):
        CalendarTools(GoogleApi(lambda: "t", transport=httpx.MockTransport(answer))).freebusy(args, CTX)


def test_a_failing_check_after_sending_is_unverified_never_an_error() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/messages/send"):
            return httpx.Response(200, json={"id": "sent1", "threadId": "t1"})
        return httpx.Response(503, json={"error": {"message": "backend"}})

    result = GmailTools(GoogleApi(lambda: "t", transport=httpx.MockTransport(answer))).send(compose(), CTX)

    assert result.verified is False and "the check failed" in result.verification
    assert result.output["message_id"] == "sent1"


def test_create_event_invites_attendees_and_verifies_the_event() -> None:
    fake = FakeGoogle()
    args = CalendarCreateEventArgs(title="Atlas sync", start=MONDAY + timedelta(hours=1),
                                   end=MONDAY + timedelta(hours=1, minutes=30), attendees=["alex@example.com"])

    result = CalendarTools(api(fake)).create_event(args, CTX)

    post = next(r for r in fake.requests if r.method == "POST")
    assert post.url.params["sendUpdates"] == "all"
    assert json.loads(post.content)["attendees"] == [{"email": "alex@example.com"}]
    assert result.verified and result.output["event_id"] == "e1"


def test_an_expired_access_token_is_refreshed_once() -> None:
    fake, forgotten = FakeGoogle(), []
    fake.unauthorized_once = True

    GmailTools(api(fake, forgotten)).read(GmailReadArgs(message_id="m1"), CTX)

    assert forgotten == [1]


@pytest.mark.parametrize(("status", "reason", "error_class"),
                         [(403, "rateLimitExceeded", "transient"), (403, "insufficientPermissions", "not_connected"),
                          (429, "", "transient"), (404, "", "not_found")])
def test_google_errors_are_mapped(status: int, reason: str, error_class: str) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "x", "errors": [{"reason": reason}]}})

    gmail = GmailTools(GoogleApi(lambda: "t", transport=httpx.MockTransport(answer)))
    with pytest.raises(ToolError) as caught:
        gmail.read(GmailReadArgs(message_id="m1"), CTX)
    assert caught.value.error_class == error_class


# ---- sign-in state ----------------------------------------------------------------------------------------------

def client_file(tmp_path: Path, kind: str = "installed") -> Path:
    path = tmp_path / "client.json"
    path.write_text(json.dumps({kind: {"client_id": "id.apps.googleusercontent.com", "client_secret": "s"}}))
    return path


class Vault:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def read(self, name: str) -> str | None:
        return self.values.get(name)

    def write(self, name: str, value: str) -> None:
        self.values[name] = value

    def delete(self, name: str) -> None:
        self.values.pop(name, None)


def auth(vault: Vault, refresher: Any = None, revoke_ok: bool = True) -> GoogleAuth:
    return GoogleAuth(Database.in_memory(), vault.read, vault.write, vault.delete,
                      refresher=refresher or (lambda client, token: ("fresh-access", 4_102_444_800.0)),
                      sign_in=lambda client: ("refresh-1", "access-1"), account_lookup=lambda token: "maya@example.com",
                      revoke=lambda token: revoke_ok)


def test_only_desktop_app_clients_are_accepted(tmp_path: Path) -> None:
    assert load_client(str(client_file(tmp_path))).client_id.endswith("googleusercontent.com")
    with pytest.raises(ValueError, match="Desktop app"):
        load_client(str(client_file(tmp_path, kind="web")))


@pytest.mark.parametrize("path", [r"\\server\share\client.json", "client.json", r"C:\Keys\client.txt"])
def test_client_files_must_be_local_json_files(path: str) -> None:
    with pytest.raises(ValueError, match="full path"):
        load_client(path)


def test_disconnect_says_so_when_google_does_not_confirm_the_revoke(tmp_path: Path) -> None:
    vault = Vault()
    google = auth(vault, revoke_ok=False)
    google.set_client_path(str(client_file(tmp_path)))
    google.sign_in_now()

    note = google.disconnect()

    assert note is not None and "myaccount.google.com" in note
    assert "GOOGLE_OAUTH_TOKEN" not in vault.values


def test_sign_in_stores_the_refresh_token_and_shows_the_account(tmp_path: Path) -> None:
    vault = Vault()
    google = auth(vault)
    google.set_client_path(str(client_file(tmp_path)))

    google.sign_in_now()

    assert json.loads(vault.values["GOOGLE_OAUTH_TOKEN"])["refresh_token"] == "refresh-1"
    state = google.state()
    assert state.ready and "maya@example.com" in state.detail


def test_a_revoked_sign_in_asks_to_reconnect(tmp_path: Path) -> None:
    def revoked(client: Any, token: str) -> tuple[str, float]:
        raise SignInExpired()

    vault = Vault()
    google = auth(vault, refresher=revoked)
    google.set_client_path(str(client_file(tmp_path)))
    vault.write("GOOGLE_OAUTH_TOKEN", json.dumps({"refresh_token": "old", "account": "maya@example.com"}))

    with pytest.raises(ToolError) as caught:
        google.access_token()

    assert caught.value.error_class == "not_connected" and "Reconnect" in caught.value.message
    assert google.state().ready is False and "Reconnect" in google.state().detail


def test_disconnect_forgets_the_token(tmp_path: Path) -> None:
    vault = Vault()
    google = auth(vault)
    google.set_client_path(str(client_file(tmp_path)))
    google.sign_in_now()

    google.disconnect()

    assert "GOOGLE_OAUTH_TOKEN" not in vault.values and google.state().ready is False


def test_without_a_client_file_google_explains_what_to_add() -> None:
    state = auth(Vault()).state()

    assert state.ready is False and "OAuth client" in state.detail


def test_access_tokens_are_cached_until_they_expire(tmp_path: Path) -> None:
    calls: list[int] = []

    def refresher(client: Any, token: str) -> tuple[str, float]:
        calls.append(1)
        return "fresh", datetime.now(UTC).timestamp() + 3600

    vault = Vault()
    google = auth(vault, refresher=refresher)
    google.set_client_path(str(client_file(tmp_path)))
    vault.write("GOOGLE_OAUTH_TOKEN", json.dumps({"refresh_token": "r", "account": "a@example.com"}))

    assert google.access_token() == "fresh" and google.access_token() == "fresh"
    assert calls == [1]
