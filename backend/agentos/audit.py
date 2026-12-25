"""Append-only, hash-chained audit log.

Each event stores prev_hash and hash = SHA-256(canonical JSON of the event fields + prev_hash). Verify walks the
chain: an edited event breaks its own hash, a deleted event breaks the next event's prev_hash, and a deleted last
event is caught by comparing the highest sequence number ever issued with the last row present.
Secrets are redacted before anything is written.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from agentos.db import Database, utc_now
from agentos.secret_scan import redact_secrets

GENESIS_HASH = "0" * 64
REDACTED = "[redacted]"
# A key is sensitive if its normalised name contains any of these (x-api-key, accessToken, client_secret_value...).
SENSITIVE_MARKERS = ("token", "secret", "password", "passwd", "api_key", "apikey", "authorization", "cookie",
                     "bearer", "private_key", "access_key", "credential")
DEFAULT_LIST_LIMIT = 200


def _is_sensitive(key: object) -> bool:
    normalised = str(key).lower().replace("-", "_")
    return any(marker in normalised for marker in SENSITIVE_MARKERS)


def redact(value: Any) -> Any:
    """Return a copy with the values of sensitive keys replaced and secret-looking text (keys, tokens, passwords typed
    into a goal or an error) masked in every string. The input is never modified."""
    if isinstance(value, dict):
        return {k: REDACTED if _is_sensitive(k) else redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_prefix(text: str) -> str:
    return f"{_like_escape(text)}%"


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_hash(fields: dict[str, Any], prev_hash: str) -> str:
    return hashlib.sha256(f"{prev_hash}|{canonical_json(fields)}".encode()).hexdigest()


@dataclass(frozen=True)
class AuditEvent:
    seq: int
    event_id: str
    ts: str
    actor: str
    profile_id: str | None
    run_id: str | None
    event_type: str
    payload: dict[str, Any]
    prev_hash: str
    hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq, "event_id": self.event_id, "ts": self.ts, "actor": self.actor,
            "profile_id": self.profile_id, "run_id": self.run_id, "event_type": self.event_type,
            "payload": self.payload, "prev_hash": self.prev_hash, "hash": self.hash,
        }


@dataclass(frozen=True)
class ChainCheck:
    verified: bool
    events: int
    first_bad_seq: int | None

    def to_dict(self) -> dict[str, Any]:
        return {"verified": self.verified, "events": self.events, "first_bad_seq": self.first_bad_seq}


def _hashed_fields(event_id: str, ts: str, actor: str, profile_id: str | None, run_id: str | None,
                   event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"event_id": event_id, "ts": ts, "actor": actor, "profile_id": profile_id, "run_id": run_id,
            "event_type": event_type, "payload": payload}


def _from_row(row: sqlite3.Row) -> AuditEvent:
    return AuditEvent(
        seq=row["seq"], event_id=row["event_id"], ts=row["ts"], actor=row["actor"], profile_id=row["profile_id"],
        run_id=row["run_id"], event_type=row["event_type"], payload=json.loads(row["payload_json"]),
        prev_hash=row["prev_hash"], hash=row["hash"],
    )


class AuditLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    def append(self, event_type: str, *, actor: str, payload: dict[str, Any] | None = None,
               run_id: str | None = None, profile_id: str | None = None) -> AuditEvent:
        clean = redact(payload or {})
        event_id, ts = uuid.uuid4().hex, utc_now()
        fields = _hashed_fields(event_id, ts, actor, profile_id, run_id, event_type, clean)
        with self.db.transaction() as conn:
            last = conn.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
            prev_hash = last["hash"] if last else GENESIS_HASH
            digest = compute_hash(fields, prev_hash)
            cursor = conn.execute(
                "INSERT INTO audit_events (event_id, ts, actor, profile_id, run_id, event_type, payload_json, prev_hash, hash)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (event_id, ts, actor, profile_id, run_id, event_type, canonical_json(clean), prev_hash, digest),
            )
        return AuditEvent(cursor.lastrowid or 0, event_id, ts, actor, profile_id, run_id, event_type, clean, prev_hash, digest)

    def list(self, *, run_id: str | None = None, limit: int = DEFAULT_LIST_LIMIT, event_type: str | None = None,
             actor: str | None = None, outcome: str | None = None, text: str | None = None) -> list[AuditEvent]:
        """The newest matching events, oldest first. Every filter is optional and bound as a parameter.
        event_type and actor match a prefix ("approval." or "agent:"); outcome matches the payload's status or
        decision, case-insensitively; text matches the event type or payload."""
        clauses: list[str] = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("run_id = ?")
            params.append(run_id)
        if event_type:
            clauses.append("event_type LIKE ? ESCAPE '\\'")
            params.append(_like_prefix(event_type))
        if actor:
            clauses.append("actor LIKE ? ESCAPE '\\'")
            params.append(_like_prefix(actor))
        if outcome:
            clauses.append("lower(COALESCE(json_extract(payload_json, '$.status'), "
                           "json_extract(payload_json, '$.decision'), '')) = lower(?)")
            params.append(outcome)
        if text:
            clauses.append("(event_type LIKE ? ESCAPE '\\' OR payload_json LIKE ? ESCAPE '\\')")
            pattern = f"%{_like_escape(text)}%"
            params.extend([pattern, pattern])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.db.query(f"SELECT * FROM audit_events {where} ORDER BY seq DESC LIMIT ?", (*params, limit))
        return [_from_row(r) for r in reversed(rows)]

    def verify(self) -> ChainCheck:
        with self.db.transaction():  # rows and the issued-sequence counter must come from the same snapshot
            rows = self.db.query("SELECT * FROM audit_events ORDER BY seq")
            issued = self.db.query_one("SELECT seq FROM sqlite_sequence WHERE name = 'audit_events'")
        expected_prev = GENESIS_HASH
        for row in rows:
            event = _from_row(row)
            fields = _hashed_fields(event.event_id, event.ts, event.actor, event.profile_id, event.run_id,
                                    event.event_type, event.payload)
            if event.prev_hash != expected_prev or compute_hash(fields, event.prev_hash) != event.hash:
                return ChainCheck(verified=False, events=len(rows), first_bad_seq=event.seq)
            expected_prev = event.hash
        last_seq = rows[-1]["seq"] if rows else 0
        if issued and int(issued["seq"]) > last_seq:
            return ChainCheck(verified=False, events=len(rows), first_bad_seq=last_seq + 1)
        return ChainCheck(verified=True, events=len(rows), first_bad_seq=None)
