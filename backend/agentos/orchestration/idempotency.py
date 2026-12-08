"""W05-B: idempotent side effects.

Every approved action has a stable key built from its run, step and approved payload hash. Each real attempt is recorded
before the connector is called and finished afterwards, so after a lost response, a timeout or a restart AgentOS checks
the app for the earlier effect instead of acting twice. This module records and reads attempts; it never executes one.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from agentos.db import Database, utc_now

STARTED, SUCCEEDED, FAILED, UNCERTAIN, RECOVERED = "started", "succeeded", "failed", "uncertain", "recovered"
DONE = frozenset({SUCCEEDED, RECOVERED})  # the effect happened: never act again for this key
UNKNOWN = frozenset({STARTED, UNCERTAIN})  # it may have happened: check the app before anything else
MAX_DETAIL_CHARS = 2_000


def action_key(run_id: str, step_key: str, payload_hash: str) -> str:
    """The same approved payload for the same step always has the same key, whichever approval authorized it."""
    return hashlib.sha256(f"{run_id}|{step_key}|{payload_hash}".encode()).hexdigest()


@dataclass(frozen=True)
class AttemptView:
    attempt_id: str
    idempotency_key: str
    run_id: str
    step_key: str
    tool: str
    payload_hash: str
    approval_id: str | None
    status: str
    external_ref: str | None
    detail: dict[str, Any]
    started_at: str
    finished_at: str | None

    def to_dict(self) -> dict[str, Any]:
        return {"attempt_id": self.attempt_id, "step": self.step_key, "tool": self.tool, "status": self.status,
                "approval_id": self.approval_id, "external_ref": self.external_ref, "started_at": self.started_at,
                "finished_at": self.finished_at}


def _from_row(row: sqlite3.Row) -> AttemptView:
    return AttemptView(row["attempt_id"], row["idempotency_key"], row["run_id"], row["step_key"], row["tool"],
                       row["payload_hash"], row["approval_id"], row["status"], row["external_ref"],
                       json.loads(row["detail_json"] or "{}"), row["started_at"], row["finished_at"])


def _safe_detail(detail: dict[str, Any] | None) -> str:
    text = json.dumps(detail or {}, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_DETAIL_CHARS else json.dumps({"truncated": True})


class ActionLedger:
    def __init__(self, db: Database) -> None:
        self._db = db

    def latest(self, key: str) -> AttemptView | None:
        row = self._db.query_one("SELECT * FROM action_attempts WHERE idempotency_key = ? "
                                 "ORDER BY started_at DESC, rowid DESC LIMIT 1", (key,))
        return _from_row(row) if row else None

    def for_run(self, run_id: str) -> list[AttemptView]:
        rows = self._db.query("SELECT * FROM action_attempts WHERE run_id = ? ORDER BY started_at, rowid", (run_id,))
        return [_from_row(r) for r in rows]

    def begin(self, key: str, run_id: str, step_key: str, tool: str, payload_hash: str,
              approval_id: str | None) -> str:
        """Durably record an attempt immediately before the connector is called."""
        attempt_id = uuid.uuid4().hex
        self._db.execute(
            "INSERT INTO action_attempts (attempt_id, idempotency_key, run_id, step_key, tool, payload_hash, approval_id,"
            " status, started_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (attempt_id, key, run_id, step_key, tool, payload_hash, approval_id, STARTED, utc_now()))
        return attempt_id

    def finish(self, attempt_id: str, status: str, *, external_ref: str | None = None,
               detail: dict[str, Any] | None = None) -> None:
        self._db.execute("UPDATE action_attempts SET status = ?, external_ref = ?, detail_json = ?, finished_at = ? "
                         "WHERE attempt_id = ?", (status, external_ref, _safe_detail(detail), utc_now(), attempt_id))

    def mark_interrupted(self) -> int:
        """After a restart, an attempt still 'started' may have reached the app: it becomes uncertain, never failed."""
        rows = self._db.query("SELECT attempt_id FROM action_attempts WHERE status = ?", (STARTED,))
        for row in rows:
            self.finish(row["attempt_id"], UNCERTAIN, detail={"reason": "AgentOS stopped while the action was running."})
        return len(rows)
