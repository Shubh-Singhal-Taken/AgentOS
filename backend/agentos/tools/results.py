"""Typed provider-independent result payloads and safe validation for every production tool."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, RootModel, StringConstraints, ValidationError, model_validator

from agentos.tools.base import ToolResult

MAX_RESULT_ITEMS = 200
Nonempty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
Text = Annotated[str, StringConstraints(max_length=200_000)]
MemoryKind = Literal["preference", "project", "team", "episode", "feedback"]


def _aware_iso(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("must be an ISO 8601 date-time") from exc
    if parsed.utcoffset() is None:
        raise ValueError("must include a UTC offset")
    return value


def _http_url(value: str) -> str:
    if not value.startswith(("https://", "http://")) or any(character.isspace() for character in value):
        raise ValueError("must be an HTTP(S) URL")
    return value


def _optional_http_url(value: str) -> str:
    return _http_url(value) if value else value


IsoDateTime = Annotated[str, AfterValidator(_aware_iso)]
HttpUrl = Annotated[str, AfterValidator(_http_url)]
OptionalHttpUrl = Annotated[str, AfterValidator(_optional_http_url)]


class ToolPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ResultList(RootModel[list[Any]]):
    model_config = ConfigDict(strict=True)


class FileSearchHit(ToolPayload):
    path: Nonempty
    name: Nonempty
    size: int = Field(ge=0)
    modified: IsoDateTime
    text: Text | None = None
    truncated: bool | None = None


class FilesSearchResult(ResultList):
    root: list[FileSearchHit] = Field(max_length=MAX_RESULT_ITEMS)


class FilesReadResult(ToolPayload):
    path: Nonempty
    name: Nonempty
    text: Text
    truncated: bool
    characters: int = Field(ge=0)


class FilesMoveResult(ToolPayload):
    from_: Nonempty = Field(alias="from")
    to: Nonempty


class FilesDeleteResult(ToolPayload):
    recycled: Nonempty


class WebSearchItem(ToolPayload):
    title: Text
    url: HttpUrl
    snippet: Text


class WebSearchResult(ResultList):
    root: list[WebSearchItem] = Field(max_length=MAX_RESULT_ITEMS)


class WebFetchResult(ToolPayload):
    url: HttpUrl
    text: Annotated[str, StringConstraints(min_length=1, max_length=200_000)]
    truncated: bool


class GmailSearchItem(ToolPayload):
    id: Nonempty
    from_: Text = Field(alias="from")
    to: Text
    subject: Text
    date: Text
    snippet: Text


class GmailSearchResult(ResultList):
    root: list[GmailSearchItem] = Field(max_length=MAX_RESULT_ITEMS)


class GmailReadResult(ToolPayload):
    id: Nonempty
    from_: Text = Field(alias="from")
    to: Text
    cc: Text
    subject: Text
    date: Text
    text: Text


class GmailDraftResult(ToolPayload):
    draft_id: str = Field(max_length=500)
    message_id: str = Field(max_length=500)


class GmailSendResult(ToolPayload):
    message_id: str = Field(max_length=500)
    thread_id: str = Field(max_length=500)


class CalendarSlot(ToolPayload):
    start: IsoDateTime
    end: IsoDateTime

    @model_validator(mode="after")
    def chronological(self) -> CalendarSlot:
        if datetime.fromisoformat(self.end.replace("Z", "+00:00")) <= datetime.fromisoformat(
                self.start.replace("Z", "+00:00")):
            raise ValueError("end must be later than start")
        return self


class CalendarFreeBusyResult(ToolPayload):
    slots: list[CalendarSlot] = Field(max_length=MAX_RESULT_ITEMS)
    unknown: list[Nonempty] = Field(max_length=100)
    time_zone: Nonempty


class CalendarCreateEventResult(ToolPayload):
    event_id: str = Field(max_length=500)
    link: OptionalHttpUrl
    start: IsoDateTime
    end: IsoDateTime

    @model_validator(mode="after")
    def chronological(self) -> CalendarCreateEventResult:
        if datetime.fromisoformat(self.end.replace("Z", "+00:00")) <= datetime.fromisoformat(
                self.start.replace("Z", "+00:00")):
            raise ValueError("end must be later than start")
        return self


class SlackChannel(ToolPayload):
    id: Nonempty
    name: Nonempty
    is_private: bool
    is_member: bool
    members: int = Field(ge=0)


class SlackChannelsResult(ResultList):
    root: list[SlackChannel] = Field(max_length=MAX_RESULT_ITEMS)


class SlackMessage(ToolPayload):
    author: Text
    text: Text
    time: IsoDateTime
    permalink: HttpUrl
    replies: int = Field(ge=0)


class SlackHistoryResult(ResultList):
    root: list[SlackMessage] = Field(max_length=MAX_RESULT_ITEMS)


class SlackPostResult(ToolPayload):
    ts: str = Field(max_length=100)
    channel: Nonempty
    permalink: OptionalHttpUrl


class GitHubIssueItem(ToolPayload):
    number: int = Field(gt=0)
    title: Nonempty
    state: Nonempty
    author: Text
    labels: list[Nonempty] = Field(max_length=100)
    url: HttpUrl
    updated_at: IsoDateTime


class GitHubIssuesResult(ResultList):
    root: list[GitHubIssueItem] = Field(max_length=MAX_RESULT_ITEMS)


class GitHubPullRequestItem(ToolPayload):
    number: int = Field(gt=0)
    title: Nonempty
    state: Nonempty
    author: Text
    draft: bool
    url: HttpUrl
    updated_at: IsoDateTime


class GitHubPullRequestsResult(ResultList):
    root: list[GitHubPullRequestItem] = Field(max_length=MAX_RESULT_ITEMS)


class GitHubCreateIssueResult(ToolPayload):
    number: int = Field(gt=0)
    url: OptionalHttpUrl


class DiscordMessage(ToolPayload):
    author: Text
    content: Text
    time: IsoDateTime


class DiscordMessagesResult(ResultList):
    root: list[DiscordMessage] = Field(max_length=MAX_RESULT_ITEMS)


class DiscordPostResult(ToolPayload):
    message_id: str = Field(max_length=100)
    channel: Nonempty


class MemorySearchItem(ToolPayload):
    item_id: Nonempty
    type: MemoryKind
    content: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]
    source: Text | None
    updated_at: IsoDateTime


class MemorySearchResult(ResultList):
    root: list[MemorySearchItem] = Field(max_length=MAX_RESULT_ITEMS)


class MemorySaveResult(ToolPayload):
    item_id: Nonempty
    type: MemoryKind
    content: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]


REQUIRED_WHEN_VERIFIED: dict[str, tuple[str, ...]] = {
    "gmail.draft": ("draft_id", "message_id"),
    "gmail.send": ("message_id", "thread_id"),
    "calendar.create_event": ("event_id",),
    "slack.post_message": ("ts", "permalink"),
    "github.create_issue": ("url",),
    "discord.post_message": ("message_id",),
}


class ToolResultInvalid(Exception):
    """A connector returned an invalid envelope/payload. Details contain locations, never the payload itself."""

    def __init__(self, tool: str, details: tuple[str, ...]) -> None:
        self.tool = tool
        self.details = details
        self.message = f"{tool} returned a malformed result ({'; '.join(details)})."
        super().__init__(self.message)

    def metadata(self) -> dict[str, Any]:
        return {"result_validation": "malformed", "details": list(self.details)}


def _schema_details(exc: ValidationError) -> tuple[str, ...]:
    return tuple(f"{'.'.join(str(part) for part in error['loc']) or 'result'}: {error['msg']}"
                 for error in exc.errors()[:4])


def validate_tool_result(tool: str, result_model: type[BaseModel], result: Any) -> Any:
    """Validate and normalize without changing the documented JSON shape. Raises only ToolResultInvalid."""
    if not isinstance(result, ToolResult):
        raise ToolResultInvalid(tool, ("result: connector did not return a ToolResult envelope",))
    envelope_errors = []
    if not isinstance(result.summary, str) or not result.summary.strip():
        envelope_errors.append("summary: must be a non-empty string")
    if type(result.verified) is not bool:
        envelope_errors.append("verified: must be a boolean")
    if not isinstance(result.verification, str):
        envelope_errors.append("verification: must be a string")
    if envelope_errors:
        raise ToolResultInvalid(tool, tuple(envelope_errors))
    try:
        validated = result_model.model_validate(result.output)
    except ValidationError as exc:
        raise ToolResultInvalid(tool, _schema_details(exc)) from exc
    normalized = validated.model_dump(mode="json", by_alias=True, exclude_unset=True)
    if result.verified and isinstance(normalized, dict):
        missing = [field for field in REQUIRED_WHEN_VERIFIED.get(tool, ()) if not normalized.get(field)]
        if missing:
            raise ToolResultInvalid(tool, tuple(f"{field}: required for a verified result" for field in missing))
    return normalized
