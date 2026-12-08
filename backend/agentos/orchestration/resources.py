"""Durable execution budgets and actual resource accounting. No token usage is inferred when providers omit it."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agentos.audit import AuditLog
from agentos.db import Database

DEFAULT_ACTIVE_SECONDS = 10 * 60
DEFAULT_TOOL_CALL_LIMIT = 30
DEFAULT_TOKEN_BUDGET = 100_000
DEFAULT_MAX_ACTIVE_RUNS = 3


@dataclass(frozen=True)
class BudgetSettings:
    active_time_limit_seconds: int = DEFAULT_ACTIVE_SECONDS
    tool_call_limit: int = DEFAULT_TOOL_CALL_LIMIT
    token_budget: int | None = DEFAULT_TOKEN_BUDGET
    max_active_runs: int = DEFAULT_MAX_ACTIVE_RUNS

    def validated(self) -> BudgetSettings:
        values = (self.active_time_limit_seconds, self.tool_call_limit, self.max_active_runs)
        if any(type(value) is not int for value in values) or not all(value > 0 for value in values):
            raise ValueError("Time, tool-call and active-run limits must be positive integers.")
        if self.token_budget is not None and (type(self.token_budget) is not int or self.token_budget <= 0):
            raise ValueError("The token budget must be a positive integer or null.")
        return self

    def to_dict(self) -> dict[str, Any]:
        return {"active_time_limit_seconds": self.active_time_limit_seconds, "tool_call_limit": self.tool_call_limit,
                "token_budget": self.token_budget, "max_active_runs": self.max_active_runs}


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    def normalized(self) -> TokenUsage | None:
        if self.total_tokens is None and self.input_tokens is not None and self.output_tokens is not None:
            return TokenUsage(self.input_tokens, self.output_tokens, self.input_tokens + self.output_tokens)
        if self.input_tokens is None and self.output_tokens is None and self.total_tokens is None:
            return None
        return self


UsageRecorder = Callable[[str | None, TokenUsage | None], None]


def _integer(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _first(*values: Any) -> int | None:
    return next((value for value in values if value is not None), None)


def usage_from_response(response: Any) -> TokenUsage | None:
    """Read common LangChain Gemini/OpenAI/Ollama metadata; return None rather than estimating missing values."""
    usage = getattr(response, "usage_metadata", None) or {}
    metadata = getattr(response, "response_metadata", None) or {}
    openai = metadata.get("token_usage") or metadata.get("usage") or {}
    tokens = TokenUsage(
        _first(_integer(usage.get("input_tokens")), _integer(openai.get("prompt_tokens")),
               _integer(metadata.get("prompt_eval_count"))),
        _first(_integer(usage.get("output_tokens")), _integer(openai.get("completion_tokens")),
               _integer(metadata.get("eval_count"))),
        _first(_integer(usage.get("total_tokens")), _integer(openai.get("total_tokens"))),
    )
    return tokens.normalized()


def record_response_usage(recorder: UsageRecorder | None, run_id: str | None, response: Any) -> None:
    if recorder is not None and response is not None:
        recorder(run_id, usage_from_response(response))


def structured_parts(result: Any) -> tuple[Any, Any]:
    """LangChain include_raw wrapper -> (parsed value, raw response); scripted responses pass through unchanged."""
    if isinstance(result, dict) and "parsed" in result and "raw" in result:
        return result["parsed"], result["raw"]
    return result, None


class ResourceLimit(Exception):
    def __init__(self, reason: str, message: str, *, uncertain: bool = False) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.uncertain = uncertain


@dataclass(frozen=True)
class ResourceView:
    active_time_limit_seconds: int = DEFAULT_ACTIVE_SECONDS
    tool_call_limit: int = DEFAULT_TOOL_CALL_LIMIT
    token_budget: int | None = DEFAULT_TOKEN_BUDGET
    active_time_ms: int = 0
    tool_call_count: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    llm_call_count: int = 0
    token_usage_available: bool = False
    replan_count: int = 0
    limit_reason: str | None = None
    active_started_at: str | None = None
    queue_requested_at: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row, now: datetime | None = None) -> ResourceView:
        elapsed = row["active_time_ms"]
        if row["active_started_at"]:
            current = now or datetime.now(UTC)
            started = datetime.fromisoformat(row["active_started_at"].replace("Z", "+00:00"))
            elapsed += max(0, int((current - started).total_seconds() * 1000))
        return cls(
            row["active_time_limit_seconds"], row["tool_call_limit"], row["token_budget"], elapsed,
            row["tool_call_count"], row["input_tokens"], row["output_tokens"], row["total_tokens"],
            row["llm_call_count"], bool(row["token_usage_available"]), row["replan_count"], row["limit_reason"],
            row["active_started_at"], row["queue_requested_at"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "limits": {"active_time_seconds": self.active_time_limit_seconds, "tool_calls": self.tool_call_limit,
                       "total_tokens": self.token_budget},
            "usage": {"active_time_ms": self.active_time_ms, "tool_calls": self.tool_call_count,
                      "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                      "total_tokens": self.total_tokens, "llm_calls": self.llm_call_count,
                      "token_usage_available": self.token_usage_available, "replans": self.replan_count},
            "limit_reason": self.limit_reason, "active_started_at": self.active_started_at,
            "queue_requested_at": self.queue_requested_at,
        }


class ResourceLedger:
    """One atomic accounting path shared by planning, execution and replanning."""

    def __init__(self, db: Database, audit: AuditLog, clock: Callable[[], datetime] | None = None) -> None:
        self.db = db
        self.audit = audit
        self.clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> str:
        return self.clock().isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def start_active(self, run_id: str) -> None:
        now = self._now()
        changed = self.db.execute("UPDATE runs SET active_started_at = ? WHERE run_id = ? AND active_started_at IS NULL",
                                  (now, run_id)).rowcount
        if changed:
            self.audit.append("resource.active_started", actor="supervisor", run_id=run_id, payload={"started_at": now})

    def pause_active(self, run_id: str) -> None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT active_started_at FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None or not row["active_started_at"]:
                return
            started = datetime.fromisoformat(row["active_started_at"].replace("Z", "+00:00"))
            elapsed = max(0, int((self.clock() - started).total_seconds() * 1000))
            conn.execute("UPDATE runs SET active_time_ms = active_time_ms + ?, active_started_at = NULL WHERE run_id = ?",
                         (elapsed, run_id))
        self.audit.append("resource.active_paused", actor="supervisor", run_id=run_id,
                          payload={"added_ms": elapsed})

    def record_tool_reservation(self, run_id: str) -> None:
        changed = self.db.execute("UPDATE runs SET tool_call_count = tool_call_count + 1 "
                                  "WHERE run_id = ? AND tool_call_count < tool_call_limit", (run_id,)).rowcount
        if not changed:
            raise ResourceLimit("limit_exceeded:tool_calls", "The run reached its tool-call limit before the next invocation.")

    def record_replan(self, run_id: str) -> None:
        self.db.execute("UPDATE runs SET replan_count = replan_count + 1 WHERE run_id = ?", (run_id,))

    def record_usage(self, run_id: str | None, usage: TokenUsage | None) -> None:
        if run_id is None:
            return
        usage = usage.normalized() if usage else None
        with self.db.transaction() as conn:
            row = conn.execute("SELECT input_tokens, output_tokens, total_tokens, token_usage_available FROM runs WHERE run_id = ?",
                               (run_id,)).fetchone()
            if row is None:
                return
            values = dict(row)
            for field in ("input_tokens", "output_tokens", "total_tokens"):
                addition = getattr(usage, field) if usage else None
                if addition is not None:
                    values[field] = (values[field] or 0) + addition
            available = bool(values["token_usage_available"] or usage is not None)
            conn.execute("""UPDATE runs SET llm_call_count = llm_call_count + 1, input_tokens = ?, output_tokens = ?,
                            total_tokens = ?, token_usage_available = ? WHERE run_id = ?""",
                         (values["input_tokens"], values["output_tokens"], values["total_tokens"],
                          int(available), run_id))
        self.audit.append("resource.usage", actor="supervisor", run_id=run_id, payload={
            "available": usage is not None,
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "total_tokens": usage.total_tokens if usage else None})

    def check(self, run_id: str) -> None:
        row = self.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        if row is None:
            return
        if row["limit_reason"]:
            raise ResourceLimit(row["limit_reason"], "The run already reached an execution limit.")
        resources = ResourceView.from_row(row, self.clock())
        if resources.active_time_ms >= resources.active_time_limit_seconds * 1000:
            raise ResourceLimit("limit_exceeded:active_time", "The run reached its active execution time limit.")
        if resources.token_budget is not None and resources.total_tokens is not None:
            if resources.total_tokens > resources.token_budget:
                raise ResourceLimit("limit_exceeded:total_tokens", "The run exceeded its reported LLM token budget.")

    def remaining_seconds(self, run_id: str) -> float:
        self.check(run_id)
        row = self.db.query_one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        if row is None:
            return 0
        resources = ResourceView.from_row(row, self.clock())
        return max(0.0, resources.active_time_limit_seconds - resources.active_time_ms / 1000)
