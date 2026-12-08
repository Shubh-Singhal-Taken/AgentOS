"""Gmail and Google Calendar tools over Google's REST APIs (httpx; no heavy client library in the installer).

Every action is checked against Google afterwards: a sent email must carry the SENT label and the same subject, a
draft must exist, and an event must exist with the requested times. Email content is returned as data for the
agents; it is never treated as instructions.
"""
from __future__ import annotations

import base64
import re
from collections.abc import Callable
from datetime import datetime, time, timedelta, timezone, tzinfo
from email.message import EmailMessage
from typing import Any

import httpx

from agentos.catalog import (CalendarCreateEventArgs, CalendarFreeBusyArgs, GmailComposeArgs, GmailReadArgs,
                             GmailSearchArgs)
from agentos.tools.base import ToolContext, ToolError, ToolResult

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3"
REQUEST_TIMEOUT_S = 30
MAX_BODY_CHARS = 20_000
WORK_START, WORK_END = time(9, 0), time(18, 0)
SLOT_STEP = timedelta(minutes=30)
MAX_SLOTS = 10
RATE_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})
SCOPE_REASONS = frozenset({"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"})
TAG = re.compile(r"<[^>]+>")
SPACES = re.compile(r"[ \t]+")


class GoogleApi:
    def __init__(self, access_token: Callable[[], str], *, on_unauthorized: Callable[[], None] = lambda: None,
                 transport: httpx.BaseTransport | None = None, timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._access_token = access_token
        self._on_unauthorized = on_unauthorized
        self._transport = transport
        self._timeout = timeout

    def request(self, method: str, url: str, *, params: Any = None, json: dict[str, Any] | None = None) -> Any:
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {self._access_token()}"}
            try:
                with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                    response = client.request(method, url, params=params, json=json, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # never reached Google: nothing happened
                raise ToolError("transient", f"Could not reach Google ({type(exc).__name__}).", transient=True,
                                maybe_sent=False) from exc
            except httpx.TimeoutException as exc:
                raise ToolError("transient", "Google did not answer in time.", transient=True) from exc
            except httpx.HTTPError as exc:
                raise ToolError("transient", f"Could not reach Google ({type(exc).__name__}).", transient=True) from exc
            if response.status_code == 401 and attempt == 0:
                self._on_unauthorized()  # the access token expired early: refresh it once and try again
                continue
            _raise_for_status(response)
            return response.json() if response.content else None
        raise ToolError("not_connected", "Google sign-in expired or was revoked. Reconnect Google in Integrations.")


def _google_error(response: httpx.Response) -> tuple[str, str]:
    try:
        error = response.json().get("error", {})
    except ValueError:
        return "", ""
    if not isinstance(error, dict):
        return "", str(error)[:200]
    reasons = [e.get("reason", "") for e in error.get("errors", []) if isinstance(e, dict)]
    return (reasons[0] if reasons else str(error.get("status", ""))), str(error.get("message", ""))[:200]


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    reason, message = _google_error(response)
    if status == 401:
        raise ToolError("not_connected", "Google sign-in expired or was revoked. Reconnect Google in Integrations.")
    if status == 403 and reason in RATE_REASONS:  # refused before it ran
        raise ToolError("transient", "Google's rate limit was reached. Try again shortly.", transient=True,
                        maybe_sent=False)
    if status == 403 and reason in SCOPE_REASONS:
        raise ToolError("not_connected", "AgentOS is missing a Google permission for this. Reconnect Google in "
                                         "Integrations and allow every permission it asks for.")
    if status == 403:
        raise ToolError("forbidden", f"Google refused this ({message or 'permission denied'}).")
    if status == 404:
        raise ToolError("not_found", "Google could not find that email, draft or event.")
    if status == 409:  # refused before it ran: the same item already exists
        raise ToolError("conflict", "Google says this already exists.", maybe_sent=False)
    if status == 429:  # refused before it ran
        raise ToolError("transient", f"Google is busy (HTTP {status}). Try again shortly.", transient=True,
                        maybe_sent=False)
    if status >= 500:
        raise ToolError("transient", f"Google is busy (HTTP {status}). Try again shortly.", transient=True)
    raise ToolError("failed", f"Google refused the request (HTTP {status}){': ' + message if message else ''}.")


def read_back(check: Callable[[], Any]) -> tuple[dict[str, Any], str]:
    """Run the check after an action. The action already happened, so a failing check must never turn into an
    error (which could invite a duplicate send); it becomes an unverified result with the reason."""
    try:
        return (check() or {}), ""
    except ToolError as exc:
        return {}, f" (the check failed: {exc.message})"


# ---- Gmail ----------------------------------------------------------------------------------------------------

def _message_id(key: str) -> str:
    """A Message-ID derived from the action's idempotency key, so an earlier send can be found again."""
    return f"<{key}@agentos.local>"


def _event_id(key: str) -> str:
    """A Calendar event ID derived from the idempotency key (base32hex characters only), so Google itself refuses a
    second insert of the same approved event."""
    return f"agentos{key}"


def _raw_message(args: GmailComposeArgs, idempotency_key: str | None = None) -> str:
    message = EmailMessage()
    if idempotency_key:
        message["Message-ID"] = _message_id(idempotency_key)
    try:
        message["To"] = ", ".join(args.to)
        if args.cc:
            message["Cc"] = ", ".join(args.cc)
        message["Subject"] = args.subject
    except ValueError as exc:  # a line break in a header could add hidden recipients
        raise ToolError("validation", "The subject and addresses must not contain line breaks.") from exc
    message.set_content(args.body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in payload.get("headers", [])}


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _body_text(payload: dict[str, Any]) -> str:
    """The plain-text body; falls back to the HTML body with tags removed."""
    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict[str, Any]) -> None:
        mime, data = part.get("mimeType", ""), (part.get("body") or {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            html.append(_decode(data))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    return SPACES.sub(" ", TAG.sub(" ", "\n".join(html))).strip()


class GmailTools:
    def __init__(self, api: GoogleApi) -> None:
        self._api = api

    def _metadata(self, message_id: str, *names: str) -> dict[str, Any]:
        params = [("format", "metadata"), *(("metadataHeaders", n) for n in names)]
        return self._api.request("GET", f"{GMAIL}/messages/{message_id}", params=params) or {}

    def search(self, args: GmailSearchArgs, context: ToolContext) -> ToolResult:
        listing = self._api.request("GET", f"{GMAIL}/messages",
                                    params={"q": args.query, "maxResults": args.max_results}) or {}
        items = []
        for ref in listing.get("messages", []) or []:
            message = self._metadata(str(ref["id"]), "From", "To", "Subject", "Date")
            headers = _headers(message.get("payload", {}))
            items.append({"id": message.get("id", ref["id"]), "from": headers.get("from", ""),
                          "to": headers.get("to", ""), "subject": headers.get("subject", ""),
                          "date": headers.get("date", ""), "snippet": message.get("snippet", "")})
        return ToolResult(items, f"Found {len(items)} email(s) for “{args.query}”.")

    def read(self, args: GmailReadArgs, context: ToolContext) -> ToolResult:
        message = self._api.request("GET", f"{GMAIL}/messages/{args.message_id}", params={"format": "full"}) or {}
        payload = message.get("payload", {})
        headers = _headers(payload)
        text = _body_text(payload)
        output = {"id": message.get("id", args.message_id), "from": headers.get("from", ""),
                  "to": headers.get("to", ""), "cc": headers.get("cc", ""), "subject": headers.get("subject", ""),
                  "date": headers.get("date", ""), "text": text[:MAX_BODY_CHARS]}
        return ToolResult(output, f"Read the email “{output['subject']}”.")

    def draft(self, args: GmailComposeArgs, context: ToolContext) -> ToolResult:
        created = self._api.request("POST", f"{GMAIL}/drafts", json={"message": {"raw": _raw_message(args)}}) or {}
        draft_id = str(created.get("id", ""))
        check, problem = read_back(lambda: self._api.request("GET", f"{GMAIL}/drafts/{draft_id}",
                                                             params={"format": "metadata"}))
        verified = bool(draft_id) and check.get("id") == draft_id
        output = {"draft_id": draft_id, "message_id": str((created.get("message") or {}).get("id", ""))}
        return ToolResult(output, f"Created a Gmail draft to {', '.join(args.to)}.", verified=verified,
                          verification="Found the draft in Gmail." if verified
                          else f"Gmail accepted the draft, but it could not be found{problem}.")

    def recover_send(self, args: GmailComposeArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: find an earlier send of this approved email by its Message-ID. Never sends."""
        if not context.idempotency_key:
            return None
        found = self._api.request("GET", f"{GMAIL}/messages", params={
            "q": f"rfc822msgid:{_message_id(context.idempotency_key)}", "maxResults": 1}) or {}
        messages = found.get("messages") or []
        if not messages:
            return None
        message_id = str(messages[0].get("id", ""))
        check = self._metadata(message_id, "Subject") or {}
        if "SENT" not in (check.get("labelIds") or []):
            return None
        return ToolResult({"message_id": message_id, "thread_id": str(messages[0].get("threadId", ""))},
                          f"“{args.subject}” had already been sent.",
                          verification="Found the earlier send in Gmail's Sent folder by its Message-ID.")

    def send(self, args: GmailComposeArgs, context: ToolContext) -> ToolResult:
        raw = _raw_message(args, context.idempotency_key)
        sent = self._api.request("POST", f"{GMAIL}/messages/send", json={"raw": raw}) or {}
        message_id = str(sent.get("id", ""))
        check, problem = read_back(lambda: self._metadata(message_id, "Subject"))
        subject = _headers(check.get("payload", {})).get("subject", "")
        verified = bool(message_id) and "SENT" in (check.get("labelIds") or []) and subject == args.subject
        verification = ("Found it in Gmail's Sent folder with the same subject." if verified
                        else f"Gmail accepted the email, but it could not be confirmed in the Sent folder{problem}.")
        return ToolResult({"message_id": message_id, "thread_id": str(sent.get("threadId", ""))},
                          f"Sent “{args.subject}” to {', '.join(args.to)}.", verified=verified,
                          verification=verification)


# ---- Calendar -------------------------------------------------------------------------------------------------

def local_zone() -> tzinfo:
    """The time zone of this PC, which is the user's: working hours are the user's, not the model's guess."""
    zone = datetime.now().astimezone().tzinfo
    return zone if zone is not None else timezone.utc


def free_slots(busy: list[tuple[datetime, datetime]], start: datetime, end: datetime, minutes: int,
               limit: int = MAX_SLOTS, zone: tzinfo | None = None) -> list[tuple[datetime, datetime]]:
    """Free slots of the given length, on weekdays between 09:00 and 18:00 in the given time zone (default: that of
    start)."""
    zone, length = zone or start.tzinfo, timedelta(minutes=minutes)
    cursor = start.astimezone(zone)
    if cursor.minute % 30 or cursor.second or cursor.microsecond:  # round up to the next half hour
        cursor = cursor.replace(minute=(cursor.minute // 30) * 30, second=0, microsecond=0) + SLOT_STEP
    slots: list[tuple[datetime, datetime]] = []
    while cursor + length <= end and len(slots) < limit:
        day_start = datetime.combine(cursor.date(), WORK_START, zone)
        day_end = datetime.combine(cursor.date(), WORK_END, zone)
        next_day = day_start + timedelta(days=1)
        if cursor.weekday() >= 5 or cursor + length > day_end:
            cursor = next_day
        elif cursor < day_start:
            cursor = day_start
        elif any(b_start < cursor + length and b_end > cursor for b_start, b_end in busy):
            cursor += SLOT_STEP
        else:
            slots.append((cursor, cursor + length))
            cursor += length
    return slots


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class CalendarTools:
    def __init__(self, api: GoogleApi, zone: Callable[[], tzinfo] = local_zone) -> None:
        self._api = api
        self._zone = zone

    def freebusy(self, args: CalendarFreeBusyArgs, context: ToolContext) -> ToolResult:
        if args.time_max <= args.time_min:
            raise ToolError("validation", "The end of the time window must be after its start.")
        items = [{"id": "primary"}, *({"id": email} for email in args.attendees)]
        data = self._api.request("POST", f"{CALENDAR}/freeBusy", json={
            "timeMin": args.time_min.isoformat(), "timeMax": args.time_max.isoformat(), "items": items}) or {}
        calendars = data.get("calendars") or {}
        own = calendars.get("primary")
        if own is None or own.get("errors"):
            raise ToolError("failed", "Google did not return your own calendar's busy times, so no free slot can be "
                                      "trusted. Try again.")
        busy: list[tuple[datetime, datetime]] = []
        unknown: list[str] = []
        for calendar_id in ("primary", *args.attendees):
            calendar = calendars.get(calendar_id)
            if calendar is None or calendar.get("errors"):  # not shared with the user, or missing from the answer
                unknown.append(calendar_id)
                continue
            busy += [(_parse(b["start"]), _parse(b["end"])) for b in calendar.get("busy", [])]
        zone = self._zone()
        slots = free_slots(busy, args.time_min, args.time_max, args.duration_minutes, zone=zone)
        output = {"slots": [{"start": s.isoformat(), "end": e.isoformat()} for s, e in slots], "unknown": unknown,
                  "time_zone": str(zone)}
        hidden = (f" Could not see the calendars of {', '.join(unknown)}, so those people may be busy."
                  if unknown else "")
        return ToolResult(output, f"Found {len(slots)} free slot(s) of {args.duration_minutes} minutes.{hidden}")

    def create_event(self, args: CalendarCreateEventArgs, context: ToolContext) -> ToolResult:
        if args.end <= args.start:
            raise ToolError("validation", "The event must end after it starts.")
        body = {"summary": args.title, "description": args.description,
                "start": {"dateTime": args.start.isoformat()}, "end": {"dateTime": args.end.isoformat()},
                "attendees": [{"email": email} for email in args.attendees]}
        if context.idempotency_key:
            body["id"] = _event_id(context.idempotency_key)  # Google refuses a second insert with this ID (409)
        try:
            event = self._api.request("POST", f"{CALENDAR}/calendars/primary/events",
                                      params={"sendUpdates": "all" if args.attendees else "none"}, json=body) or {}
        except ToolError as exc:
            if exc.error_class != "conflict" or "id" not in body:
                raise
            # the same approved event already exists: use it instead of creating (and inviting) a second one
            event = self._api.request("GET", f"{CALENDAR}/calendars/primary/events/{body['id']}") or {}
        event_id = str(event.get("id", ""))
        check, problem = read_back(lambda: self._api.request("GET", f"{CALENDAR}/calendars/primary/events/{event_id}"))
        verified = (bool(event_id) and bool(check) and check.get("status") != "cancelled"
                    and _parse((check.get("start") or {}).get("dateTime", "1970-01-01T00:00:00+00:00")) == args.start
                    and _parse((check.get("end") or {}).get("dateTime", "1970-01-01T00:00:00+00:00")) == args.end)
        output = {"event_id": event_id, "link": str(event.get("htmlLink", "")),
                  "start": args.start.isoformat(), "end": args.end.isoformat()}
        invited = f" and invited {', '.join(args.attendees)}" if args.attendees else ""
        return ToolResult(output, f"Created “{args.title}”{invited}.", verified=verified,
                          verification="Found the event in Google Calendar with the same times." if verified
                          else f"Google accepted the event, but it could not be confirmed in Calendar{problem}.")

    def recover_event(self, args: CalendarCreateEventArgs, context: ToolContext) -> ToolResult | None:
        """Read-only: look up the event an earlier attempt would have created, by its deterministic ID."""
        if not context.idempotency_key:
            return None
        event_id = _event_id(context.idempotency_key)
        try:
            event = self._api.request("GET", f"{CALENDAR}/calendars/primary/events/{event_id}") or {}
        except ToolError as exc:
            if exc.error_class == "not_found":
                return None
            raise
        if not event or event.get("status") == "cancelled":
            return None
        output = {"event_id": event_id, "link": str(event.get("htmlLink", "")),
                  "start": args.start.isoformat(), "end": args.end.isoformat()}
        return ToolResult(output, f"“{args.title}” had already been created.",
                          verification="Found the earlier event in Google Calendar by its ID.")
