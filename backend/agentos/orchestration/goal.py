"""Provider-independent, source-grounded interpretation of a goal and all clarification answers."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

MAX_INTERPRETATION_JSON_CHARS = 12_000
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
RawText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Resolution = Literal["resolved", "unresolved"]
Clarifications = tuple[tuple[str, str], ...]


class InterpretationInvalid(Exception):
    """The interpreter response was malformed, ungrounded or internally inconsistent."""

    def __init__(self, errors: tuple[str, ...]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["goal", "clarification"]
    raw: RawText = Field(description="Exact contiguous excerpt from the identified source")
    clarification_index: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def index_matches_source(self) -> Provenance:
        if self.source == "goal" and self.clarification_index is not None:
            raise ValueError("goal provenance cannot have a clarification index")
        if self.source == "clarification" and self.clarification_index is None:
            raise ValueError("clarification provenance requires its one-based index")
        return self


class Grounded(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provenance: Provenance


class Person(Grounded):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    role: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] | None = None


class TimeReference(Grounded):
    start: datetime | None = None
    end: datetime | None = None
    timezone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None

    @field_validator("start", "end")
    @classmethod
    def aware_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("date-time must include a UTC offset")
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if value is None or re.fullmatch(r"[+-](?:0\d|1[0-4]):?[0-5]\d", value):
            return value
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            # Windows hosts do not always ship IANA data. Accept standard IANA syntax in that case rather than
            # rejecting a valid user timezone; malformed names and naive date-times are still refused.
            if not re.fullmatch(r"[A-Za-z]{2,}(?:_[A-Za-z0-9+-]+)?(?:/[A-Za-z0-9_+-]+){0,2}", value):
                raise ValueError("unknown timezone") from exc
        return value

    @model_validator(mode="after")
    def end_follows_start(self) -> TimeReference:
        if self.start is not None and self.end is not None and self.end <= self.start:
            raise ValueError("end must be later than start")
        return self


class Channel(Grounded):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    kind: Literal["slack", "discord", "email", "other"] = "other"


class Constraint(Grounded):
    description: Text
    kind: Literal["duration", "time_window", "preference", "scope", "output_format", "other"] = "other"


class Entity(Grounded):
    kind: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class ExpectedOutcome(Grounded):
    description: Text
    kind: Literal["summary", "message", "schedule", "research", "file_data", "memory", "other"] = "other"


class MissingInformation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["person", "time", "channel", "constraint", "entity", "expected_outcome", "other"]
    description: Text
    required: bool = True
    question: Text | None = None
    resolution: Resolution = "unresolved"


class Ambiguity(Grounded):
    kind: Literal["person", "time", "channel", "entity", "other"]
    subject: RawText
    candidates: list[RawText] = Field(default_factory=list, max_length=10)
    required: bool = True
    question: Text | None = None
    resolution: Resolution = "unresolved"


class GoalInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Text
    resolution_status: Literal["resolved", "needs_clarification"] = "resolved"
    people: list[Person] = Field(default_factory=list, max_length=20)
    times: list[TimeReference] = Field(default_factory=list, max_length=10)
    channels: list[Channel] = Field(default_factory=list, max_length=20)
    constraints: list[Constraint] = Field(default_factory=list, max_length=20)
    entities: list[Entity] = Field(default_factory=list, max_length=30)
    expected_outcomes: list[ExpectedOutcome] = Field(default_factory=list, max_length=10)
    missing_information: list[MissingInformation] = Field(default_factory=list, max_length=10)
    ambiguities: list[Ambiguity] = Field(default_factory=list, max_length=10)
    interpreted_by: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = "unspecified"
    clarification_round: int = Field(default=0, ge=0, le=100)

    def required_unresolved(self) -> tuple[MissingInformation | Ambiguity, ...]:
        return tuple(item for item in (*self.ambiguities, *self.missing_information)
                     if item.required and item.resolution == "unresolved")

    def required_question(self) -> str | None:
        unresolved = self.required_unresolved()
        return unresolved[0].question if unresolved else None

    def to_prompt_dict(self) -> dict[str, Any]:
        """Bounded validated context for the planner and workers; no provider metadata is needed by either."""
        return self.model_dump(mode="json", exclude={"interpreted_by"})


@dataclass(frozen=True)
class InterpretationRequest:
    goal: str
    clarifications: Clarifications
    local_time: str
    previous_errors: tuple[str, ...] = ()
    run_id: str | None = None


class GoalInterpreter(Protocol):
    def interpret(self, request: InterpretationRequest) -> GoalInterpretation: ...


InterpreterFactory = Callable[[], GoalInterpreter]


def _validation_error(location: str, message: str) -> str:
    return f"{location}: {message}"


def _check_provenance(item: Grounded, location: str, sources: dict[str, str], errors: list[str]) -> None:
    provenance = item.provenance
    key = "goal" if provenance.source == "goal" else f"clarification:{provenance.clarification_index}"
    source = sources.get(key)
    if source is None:
        errors.append(_validation_error(f"{location}.provenance", "source does not exist"))
    elif provenance.raw.casefold() not in source.casefold():
        errors.append(_validation_error(f"{location}.provenance.raw", "excerpt is not present in its source"))


def _check_grounded_value(value: str, item: Grounded, location: str, errors: list[str]) -> None:
    if value.casefold() not in item.provenance.raw.casefold():
        errors.append(_validation_error(location, "value is not grounded in its raw excerpt"))


def validate_interpretation(interpretation: GoalInterpretation, goal: str, clarifications: Clarifications
                            ) -> GoalInterpretation:
    """Reject schema-valid hallucinations before persistence or planning. Error text never includes extracted values."""
    errors: list[str] = []
    sources = {"goal": goal, **{f"clarification:{index}": answer
                                for index, (_, answer) in enumerate(clarifications, 1)}}
    grounded_groups = (("people", interpretation.people), ("times", interpretation.times),
                       ("channels", interpretation.channels), ("constraints", interpretation.constraints),
                       ("entities", interpretation.entities), ("expected_outcomes", interpretation.expected_outcomes),
                       ("ambiguities", interpretation.ambiguities))
    for group, items in grounded_groups:
        for index, item in enumerate(items):
            _check_provenance(item, f"{group}.{index}", sources, errors)
    for group, items, attribute in (("people", interpretation.people, "name"),
                                    ("channels", interpretation.channels, "name"),
                                    ("entities", interpretation.entities, "value"),
                                    ("ambiguities", interpretation.ambiguities, "subject")):
        for index, item in enumerate(items):
            _check_grounded_value(getattr(item, attribute), item, f"{group}.{index}.{attribute}", errors)
    all_source = "\n".join(sources.values()).casefold()
    for index, ambiguity in enumerate(interpretation.ambiguities):
        for candidate in ambiguity.candidates:
            if candidate.casefold() not in all_source:
                errors.append(_validation_error(f"ambiguities.{index}.candidates", "candidate is not present in the input"))
    unresolved = interpretation.required_unresolved()
    question = interpretation.required_question()
    if interpretation.resolution_status == "resolved" and unresolved:
        errors.append(_validation_error("resolution_status", "required unknowns still need clarification"))
    if interpretation.resolution_status == "needs_clarification" and not unresolved:
        errors.append(_validation_error("resolution_status", "no required unresolved information was supplied"))
    for index, item in enumerate(unresolved):
        if not item.question:
            errors.append(_validation_error(f"required_unresolved.{index}.question",
                                            "a concrete clarifying question is required"))
    if question is not None and len(question) > 400:
        errors.append(_validation_error("clarifying_question", "question is too long"))
    if len(interpretation.model_dump_json()) > MAX_INTERPRETATION_JSON_CHARS:
        errors.append(_validation_error("result", "interpretation exceeds the bounded context size"))
    if errors:
        raise InterpretationInvalid(tuple(errors))
    return interpretation.model_copy(update={"clarification_round": len(clarifications)})
