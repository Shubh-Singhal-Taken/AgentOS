"""Tool catalog: every action an agent can take, with its owning agent, connector, default risk tier and typed
arguments. The planner may only use tools listed here; executors are attached per connector (Days 2-4).
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from agentos.governance import RiskTier
from agentos.tools.results import (CalendarCreateEventResult, CalendarFreeBusyResult, DiscordMessagesResult,
                                   DiscordPostResult, FilesDeleteResult, FilesMoveResult, FilesReadResult,
                                   FilesSearchResult, GitHubCreateIssueResult, GitHubIssuesResult,
                                   GitHubPullRequestsResult, GmailDraftResult, GmailReadResult, GmailSearchResult,
                                   GmailSendResult, MemorySaveResult, MemorySearchResult, SlackChannelsResult,
                                   SlackHistoryResult, SlackPostResult, WebFetchResult, WebSearchResult)

AgentName = Literal["communication", "scheduler", "file_data", "research", "memory"]
MemoryType = Literal["preference", "project", "team", "episode", "feedback"]

# One plain address: no commas, quotes or angle brackets, so one entry can never become several recipients.
EmailAddress = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$",
                                                max_length=254)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=300)]
MAX_RECIPIENTS = 20
MAX_EMAIL_BODY = 20_000
DISCORD_MESSAGE_LIMIT = 2_000
SLACK_MESSAGE_LIMIT = 4_000  # Slack truncates longer text; 4,000 characters is its recommended maximum


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FilesSearchArgs(ToolArgs):
    query: Text
    folder: str | None = None
    max_results: int = Field(20, ge=1, le=100)
    include_text: bool = False  # also return the text of up to 5 matching files


class FilesPathArgs(ToolArgs):
    path: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class FilesMoveArgs(ToolArgs):
    source: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    destination: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class WebSearchArgs(ToolArgs):
    query: Text
    max_results: int = Field(5, ge=1, le=10)


class WebFetchArgs(ToolArgs):
    url: Annotated[str, StringConstraints(pattern=r"^https?://\S+$", max_length=2000)]


class GmailSearchArgs(ToolArgs):
    query: Text
    max_results: int = Field(10, ge=1, le=50)


class GmailReadArgs(ToolArgs):
    message_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,200}$")]


class GmailComposeArgs(ToolArgs):
    to: list[EmailAddress] = Field(min_length=1, max_length=MAX_RECIPIENTS)
    cc: list[EmailAddress] = Field(default_factory=list, max_length=MAX_RECIPIENTS)
    subject: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    body: Annotated[str, StringConstraints(min_length=1, max_length=MAX_EMAIL_BODY)]


class CalendarFreeBusyArgs(ToolArgs):
    attendees: list[EmailAddress] = Field(min_length=1, max_length=MAX_RECIPIENTS)
    time_min: AwareDatetime
    time_max: AwareDatetime
    duration_minutes: int = Field(ge=5, le=480)


class CalendarCreateEventArgs(ToolArgs):
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    start: AwareDatetime
    end: AwareDatetime
    attendees: list[EmailAddress] = Field(default_factory=list, max_length=MAX_RECIPIENTS)
    description: str = Field("", max_length=8_000)


SlackChannel = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class SlackListChannelsArgs(ToolArgs):
    limit: int = Field(100, ge=1, le=500)


class SlackReadArgs(ToolArgs):
    channel: SlackChannel
    limit: int = Field(50, ge=1, le=100)
    days: int | None = Field(None, ge=1, le=90)


class SlackPostArgs(ToolArgs):
    channel: SlackChannel
    text: Annotated[str, StringConstraints(min_length=1, max_length=SLACK_MESSAGE_LIMIT)]


GitHubRepo = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")]


class GitHubRepoListArgs(ToolArgs):
    repo: GitHubRepo  # owner/name
    state: Literal["open", "closed", "all"] = "open"
    limit: int = Field(20, ge=1, le=100)


class GitHubCreateIssueArgs(ToolArgs):
    repo: GitHubRepo
    title: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    body: str = Field("", max_length=20_000)


class DiscordReadArgs(ToolArgs):
    channel: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    limit: int = Field(50, ge=1, le=100)


class DiscordPostArgs(ToolArgs):
    channel: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    content: Annotated[str, StringConstraints(min_length=1, max_length=DISCORD_MESSAGE_LIMIT)]


class MemorySearchArgs(ToolArgs):
    query: Text
    type: MemoryType | None = None
    limit: int = Field(5, ge=1, le=20)


class MemorySaveArgs(ToolArgs):
    type: MemoryType
    content: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    agent: AgentName
    connector: str
    risk: RiskTier
    description: str
    args_model: type[ToolArgs]
    result_model: type[BaseModel]  # required typed output, enforced after every production tool call
    returns: str = ""  # human-readable shape retained for planner/API compatibility

    def to_public(self) -> dict[str, Any]:
        return {"name": self.name, "agent": self.agent, "connector": self.connector, "risk": self.risk.value,
                "description": self.description, "returns": self.returns,
                "args_schema": self.args_model.model_json_schema(),
                "result_schema": self.result_model.model_json_schema()}


class Catalog:
    def __init__(self, specs: Mapping[str, ToolSpec]) -> None:
        for spec in specs.values():
            if not isinstance(spec.result_model, type) or not issubclass(spec.result_model, BaseModel):
                raise ValueError(f"{spec.name} must declare a Pydantic result_model.")
        self._specs = MappingProxyType(dict(specs))

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def __iter__(self) -> Iterator[ToolSpec]:
        return iter(self._specs.values())

    def __len__(self) -> int:
        return len(self._specs)


_R, _W, _H = RiskTier.READ, RiskTier.WRITE, RiskTier.HIGH_IMPACT

_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec("files.search", "file_data", "files", _R,
             "Find files by name, folder or content within the allowed scope. Set include_text to true to also get "
             "the text of up to 5 matching files in the same step (best for 'read my notes about X').",
             FilesSearchArgs, FilesSearchResult, "a list of {path, name, size, modified, text (only with include_text)}, best match first"),
    ToolSpec("files.read", "file_data", "files", _R, "Read the text of one file within the allowed scope.",
             FilesPathArgs, FilesReadResult, "{path, name, text, truncated, characters}"),
    ToolSpec("files.move", "file_data", "files", _W, "Move or rename a file within the allowed scope.", FilesMoveArgs, FilesMoveResult,
             "{from, to}"),
    ToolSpec("files.delete", "file_data", "files", _H, "Move a file to the Recycle Bin (never a permanent delete).",
             FilesPathArgs, FilesDeleteResult, "{recycled}"),
    ToolSpec("web.search", "research", "web", _R, "Search the web and return titles, URLs and snippets.",
             WebSearchArgs, WebSearchResult, "a list of {title, url, snippet}"),
    ToolSpec("web.fetch", "research", "web", _R, "Fetch the readable text of one web page.", WebFetchArgs, WebFetchResult,
             "{url, text, truncated}"),
    ToolSpec("gmail.search", "communication", "google", _R, "Search the user's Gmail with a Gmail query.",
             GmailSearchArgs, GmailSearchResult, "a list of {id, from, to, subject, date, snippet}, newest first"),
    ToolSpec("gmail.read", "communication", "google", _R, "Read one Gmail message by ID.", GmailReadArgs, GmailReadResult,
             "{id, from, to, cc, subject, date, text}"),
    ToolSpec("gmail.draft", "communication", "google", _W, "Create a Gmail draft (nothing is sent).",
             GmailComposeArgs, GmailDraftResult, "{draft_id, message_id}"),
    ToolSpec("gmail.send", "communication", "google", _H, "Send an email from the user's Gmail.", GmailComposeArgs, GmailSendResult,
             "{message_id, thread_id}"),
    ToolSpec("calendar.freebusy", "scheduler", "google", _R,
             "Find free time slots of the given length when all attendees are free, within a time window.",
             CalendarFreeBusyArgs, CalendarFreeBusyResult, "{slots: list of {start, end}, unknown: attendees whose calendars are not visible}"),
    ToolSpec("calendar.create_event", "scheduler", "google", _H,
             "Create a Google Calendar event and invite attendees.", CalendarCreateEventArgs, CalendarCreateEventResult,
             "{event_id, link, start, end}"),
    ToolSpec("slack.list_channels", "communication", "slack", _R,
             "List the Slack channels the bot can see and whether it is a member (it can only read and post in "
             "channels it is a member of).", SlackListChannelsArgs, SlackChannelsResult,
             "a list of {id, name, is_private, is_member, members}, member channels first"),
    ToolSpec("slack.read_channel_history", "communication", "slack", _R,
             "Read recent messages from a Slack channel (name or ID). Set days to read only the last N days.",
             SlackReadArgs, SlackHistoryResult, "a list of {author, text, time, permalink, replies}, oldest first"),
    ToolSpec("slack.post_message", "communication", "slack", _H,
             "Post a message to a Slack channel. @mentions are sent as plain text and notify no one.", SlackPostArgs, SlackPostResult,
             "{ts, channel, permalink}"),
    ToolSpec("github.list_issues", "research", "github", _R,
             "List issues in a GitHub repository (owner/name), newest activity first.", GitHubRepoListArgs, GitHubIssuesResult,
             "a list of {number, title, state, author, labels, url, updated_at}"),
    ToolSpec("github.list_pull_requests", "research", "github", _R,
             "List pull requests in a GitHub repository (owner/name), newest activity first.", GitHubRepoListArgs, GitHubPullRequestsResult,
             "a list of {number, title, state, author, draft, url, updated_at}"),
    ToolSpec("github.create_issue", "communication", "github", _H,
             "Create an issue in a GitHub repository (owner/name). Other people can see it.", GitHubCreateIssueArgs, GitHubCreateIssueResult,
             "{number, url}"),
    ToolSpec("discord.read_channel", "communication", "discord", _R, "Read recent messages from a Discord channel.",
             DiscordReadArgs, DiscordMessagesResult, "a list of {author, content, time}, oldest first"),
    ToolSpec("discord.post_message", "communication", "discord", _H, "Post a message to a Discord channel.",
             DiscordPostArgs, DiscordPostResult, "{message_id, channel}"),
    ToolSpec("memory.search", "memory", "memory", _R,
             "Search the user's saved preferences, projects, team facts and history.", MemorySearchArgs, MemorySearchResult,
             "a list of {item_id, type, content, source, updated_at}"),
    ToolSpec("memory.save", "memory", "memory", _W,
             "Save a preference, project fact, team fact or note for later runs.", MemorySaveArgs, MemorySaveResult,
             "{item_id, type, content}"),
)


def default_catalog() -> Catalog:
    return Catalog({spec.name: spec for spec in _SPECS})
