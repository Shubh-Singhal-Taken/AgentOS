"""Hash-chained audit log: append, verify, tamper and deletion detection, secret redaction."""
import sqlite3
from collections.abc import Sequence

import pytest

from agentos.audit import GENESIS_HASH, AuditLog, redact
from agentos.db import Database


@pytest.fixture()
def audit() -> AuditLog:
    return AuditLog(Database.in_memory())


def tamper(audit: AuditLog, sql: str, params: Sequence[object]) -> None:
    """Someone with direct access to the database file can drop the append-only triggers first;
    the hash chain must still catch the change."""
    audit.db.execute("DROP TRIGGER IF EXISTS audit_events_no_update")
    audit.db.execute("DROP TRIGGER IF EXISTS audit_events_no_delete")
    audit.db.execute(sql, params)


def test_audit_rows_cannot_be_edited_or_deleted_through_sql(audit: AuditLog) -> None:
    event = audit.append("run.created", actor="x")

    with pytest.raises(sqlite3.DatabaseError):
        audit.db.execute("UPDATE audit_events SET actor = 'mallory' WHERE seq = ?", (event.seq,))
    with pytest.raises(sqlite3.DatabaseError):
        audit.db.execute("DELETE FROM audit_events WHERE seq = ?", (event.seq,))
    assert audit.verify().verified


def test_first_event_links_to_genesis_and_chain_verifies(audit: AuditLog) -> None:
    first = audit.append("run.created", actor="profile:p1", payload={"goal": "Brief me"}, run_id="r1")
    second = audit.append("plan.validated", actor="supervisor", payload={"steps": 3}, run_id="r1")

    assert first.prev_hash == GENESIS_HASH
    assert second.prev_hash == first.hash
    check = audit.verify()
    assert check.verified is True
    assert check.events == 2
    assert check.first_bad_seq is None


def test_edited_payload_is_detected_at_its_sequence_number(audit: AuditLog) -> None:
    audit.append("run.created", actor="profile:p1", payload={"goal": "a"})
    target = audit.append("tool.result", actor="executor", payload={"sent_to": ["alex@example.com"]})
    audit.append("run.finished", actor="supervisor", payload={})

    tamper(audit, "UPDATE audit_events SET payload_json = ? WHERE seq = ?", ('{"sent_to":["mallory@example.com"]}', target.seq))

    check = audit.verify()
    assert check.verified is False
    assert check.first_bad_seq == target.seq


def test_deleted_middle_event_breaks_the_chain(audit: AuditLog) -> None:
    audit.append("a", actor="x")
    middle = audit.append("b", actor="x")
    audit.append("c", actor="x")

    tamper(audit, "DELETE FROM audit_events WHERE seq = ?", (middle.seq,))

    check = audit.verify()
    assert check.verified is False
    assert check.first_bad_seq == middle.seq + 1


def test_deleted_last_event_is_detected(audit: AuditLog) -> None:
    audit.append("a", actor="x")
    last = audit.append("b", actor="x")

    tamper(audit, "DELETE FROM audit_events WHERE seq = ?", (last.seq,))

    check = audit.verify()
    assert check.verified is False
    assert check.first_bad_seq == last.seq


def test_empty_log_verifies(audit: AuditLog) -> None:
    assert audit.verify().verified is True


def test_list_filters_by_run(audit: AuditLog) -> None:
    audit.append("a", actor="x", run_id="r1")
    audit.append("b", actor="x", run_id="r2")

    events = audit.list(run_id="r1")

    assert [e.event_type for e in events] == ["a"]


def test_secrets_are_redacted_before_storage(audit: AuditLog) -> None:
    event = audit.append("integration.connected", actor="x", payload={"bot_token": "abc", "nested": {"api_key": "k"}, "ok": 1})

    assert event.payload == {"bot_token": "[redacted]", "nested": {"api_key": "[redacted]"}, "ok": 1}


def test_redaction_catches_common_key_spellings() -> None:
    cleaned = redact({"x-api-key": "a", "accessToken": "b", "Client_Secret_Value": "c", "goal": "keep"})

    assert cleaned == {"x-api-key": "[redacted]", "accessToken": "[redacted]", "Client_Secret_Value": "[redacted]",
                       "goal": "keep"}


def test_redact_handles_lists_and_leaves_input_unchanged() -> None:
    original = {"items": [{"password": "p"}, {"name": "n"}]}

    cleaned = redact(original)

    assert cleaned == {"items": [{"password": "[redacted]"}, {"name": "n"}]}
    assert original["items"][0]["password"] == "p"
