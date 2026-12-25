"""Approval requests for high-impact actions.

Each request stores the exact action (tool and filled-in arguments) and its SHA-256 hash. A decision must quote
that hash, so a person can only approve what they saw; the stored payload is hashed again before it runs, so a
payload changed in the database is refused. Requests expire (15 minutes by default) and an expired, rejected or
replaced request can never be approved later.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from agentos.privacy import args_summary
from agentos.audit import AuditLog, canonical_json
from agentos.db import Database
from agentos.governance import DEFAULT_APPROVAL_EXPIRY_MINUTES

PENDING, APPROVED, REJECTED, EXPIRED, INVALIDATED = "pending", "approved", "rejected", "expired", "invalidated"
CLOSED_STATUSES = frozenset({APPROVED, REJECTED, EXPIRED, INVALIDATED})
SYSTEM = "system"
DEFAULT_LIST_LIMIT = 100

Clock = Callable[[], datetime]


class ApprovalError(Exception):
    """A decision the service refuses: not_found, forbidden, conflict, expired, validation or confirmation_required."""

    def __init__(self, error_class: str, message: str) -> None:
        super().__init__(message)
        self.error_class = error_class
        self.message = message


def payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class ApprovalView:
    approval_id: str
    run_id: str
    step_key: str
    payload: dict[str, Any]
    payload_hash: str
    status: str
    requested_at: str
    expires_at: str
    decided_at: str | None
    decided_by: str | None
    reason: str | None
    edited_from: str | None
    reissued_from: str | None = None  # W05-B: the expired request this one asks again for (same payload)

    @property
    def tool(self) -> str:
        return str(self.payload.get("tool", ""))

    @property
    def intact(self) -> bool:
        """False if the stored payload no longer matches the hash it was requested under."""
        return payload_hash(self.payload) == self.payload_hash

    def to_dict(self) -> dict[str, Any]:
        return {"approval_id": self.approval_id, "run_id": self.run_id, "step_key": self.step_key,
                "tool": self.tool, "payload": self.payload, "payload_hash": self.payload_hash, "status": self.status,
                "requested_at": self.requested_at, "expires_at": self.expires_at, "decided_at": self.decided_at,
                "decided_by": self.decided_by, "reason": self.reason, "edited_from": self.edited_from,
                "reissued_from": self.reissued_from}


def _from_row(row: sqlite3.Row) -> ApprovalView:
    reissued = row["reissued_from"] if "reissued_from" in row.keys() else None
    return ApprovalView(row["approval_id"], row["run_id"], row["step_key"], json.loads(row["payload_json"]),
                        row["payload_hash"], row["status"], row["requested_at"], row["expires_at"],
                        row["decided_at"], row["decided_by"], row["reason"], row["edited_from"], reissued)


class ApprovalService:
    def __init__(self, db: Database, audit: AuditLog, *, clock: Clock = _utc_now,
                 expiry_minutes: int = DEFAULT_APPROVAL_EXPIRY_MINUTES) -> None:
        self.db = db
        self.audit = audit
        self.clock = clock
        self.expiry = timedelta(minutes=expiry_minutes)

    # ---- reading ----------------------------------------------------------------------------------------------

    def get(self, approval_id: str) -> ApprovalView | None:
        row = self.db.query_one("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,))
        return _from_row(row) if row else None

    def list(self, *, status: str | None = None, run_id: str | None = None, owner_id: str | None = None,
             limit: int = DEFAULT_LIST_LIMIT) -> list[ApprovalView]:
        clauses, params = [], []
        for column, value in (("a.status", status), ("a.run_id", run_id), ("r.profile_id", owner_id)):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.db.query(f"SELECT a.* FROM approvals a JOIN runs r ON r.run_id = a.run_id {where}"
                             " ORDER BY a.requested_at DESC LIMIT ?", (*params, limit))
        return [_from_row(r) for r in rows]

    def pending_for_step(self, run_id: str, step_key: str) -> ApprovalView | None:
        row = self.db.query_one("SELECT * FROM approvals WHERE run_id = ? AND step_key = ? AND status = ?"
                                " ORDER BY requested_at DESC LIMIT 1", (run_id, step_key, PENDING))
        return _from_row(row) if row else None

    def approved_for_step(self, run_id: str, step_key: str) -> ApprovalView | None:
        row = self.db.query_one("SELECT * FROM approvals WHERE run_id = ? AND step_key = ? AND status = ?"
                                " ORDER BY decided_at DESC LIMIT 1", (run_id, step_key, APPROVED))
        return _from_row(row) if row else None

    def is_expired(self, approval: ApprovalView) -> bool:
        return datetime.fromisoformat(approval.expires_at) <= self.clock()

    def due_for_expiry(self) -> list[ApprovalView]:
        rows = self.db.query("SELECT * FROM approvals WHERE status = ? AND expires_at <= ?",
                             (PENDING, _iso(self.clock())))
        return [_from_row(r) for r in rows]

    # ---- writing ----------------------------------------------------------------------------------------------

    def request(self, run_id: str, step_key: str, payload: dict[str, Any], *, edited_from: str | None = None,
                actor: str = SYSTEM, reissued_from: str | None = None) -> ApprovalView:
        """Open a request for this exact payload. Asking again for the same payload returns the open request;
        a different payload replaces it."""
        digest = payload_hash(payload)
        with self.db.transaction():
            open_request = self.pending_for_step(run_id, step_key)
            if open_request is not None and open_request.payload_hash == digest and edited_from is None:
                return open_request
            if open_request is not None:
                self.close(open_request.approval_id, INVALIDATED, reason="Replaced by a newer request.")
            now = self.clock()
            approval_id = uuid.uuid4().hex
            self.db.execute(
                "INSERT INTO approvals (approval_id, run_id, step_key, payload_json, payload_hash, status, requested_at,"
                " expires_at, edited_from, reissued_from) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (approval_id, run_id, step_key, canonical_json(payload), digest, PENDING, _iso(now),
                 _iso(now + self.expiry), edited_from, reissued_from),
            )
            self.audit.append("approval.requested", actor=actor, run_id=run_id, payload={
                "approval_id": approval_id, "step": step_key, "tool": payload.get("tool"), "payload_hash": digest,
                "args": args_summary(payload.get("args")), "edited_from": edited_from, "reissued_from": reissued_from,
                "expires_at": _iso(now + self.expiry)})
        view = self.get(approval_id)
        if view is None:  # the insert above committed, so this means the database is broken
            raise RuntimeError("The approval request was not saved.")
        return view

    def close(self, approval_id: str, status: str, *, by: str | None = None, reason: str | None = None) -> bool:
        """Move a pending request to a closed status. Returns False if it was no longer pending."""
        if status not in CLOSED_STATUSES:
            raise ValueError(f"Unknown approval status {status}")
        with self.db.transaction():
            approval = self.get(approval_id)
            if approval is None or approval.status != PENDING:
                return False
            self.db.execute("UPDATE approvals SET status = ?, decided_at = ?, decided_by = ?, reason = ?"
                            " WHERE approval_id = ? AND status = ?",
                            (status, _iso(self.clock()), by, reason, approval_id, PENDING))
            self.audit.append(f"approval.{status}", actor=f"profile:{by}" if by else SYSTEM, run_id=approval.run_id,
                              profile_id=by, payload={"approval_id": approval_id, "step": approval.step_key,
                                                      "tool": approval.tool, "payload_hash": approval.payload_hash,
                                                      "reason": reason})
        return True

    def retire_step(self, run_id: str, step_key: str, reason: str) -> int:
        """Invalidate every pending or approved request for a step, so none of them can authorize a later attempt.
        A retried action always needs a new request and a new decision."""
        with self.db.transaction():
            rows = self.db.query("SELECT * FROM approvals WHERE run_id = ? AND step_key = ? AND status IN (?, ?)",
                                 (run_id, step_key, PENDING, APPROVED))
            for row in rows:
                old = _from_row(row)
                self.db.execute("UPDATE approvals SET status = ?, reason = ? WHERE approval_id = ?",
                                (INVALIDATED, reason, old.approval_id))
                self.audit.append("approval.invalidated", actor=SYSTEM, run_id=run_id, payload={
                    "approval_id": old.approval_id, "step": step_key, "tool": old.tool,
                    "payload_hash": old.payload_hash, "reason": reason, "was": old.status})
        return len(rows)

    def invalidate_run(self, run_id: str, reason: str) -> int:
        pending = self.list(status=PENDING, run_id=run_id)
        return sum(self.close(a.approval_id, INVALIDATED, reason=reason) for a in pending)
