"""W06: structured team information per profile: names, roles, email addresses, chat handles, time zones and who
reports to whom. Planning recalls the members a goal mentions, so "Alex and Sam" resolves to real addresses and zones.
Each profile only ever sees its own team. Secrets are refused like everywhere else in memory."""
from __future__ import annotations

import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any
from zoneinfo import available_timezones

from agentos.db import Database, utc_now
from agentos.secret_scan import find_secret

EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
HANDLE = re.compile(r"^[@#]?[A-Za-z0-9._-]{1,80}$")
MAX_NAME, MAX_ROLE = 100, 100
MAX_MEMBERS = 500
ZONE_AREAS = frozenset({"Africa", "America", "Antarctica", "Arctic", "Asia", "Atlantic", "Australia", "Europe",
                        "Indian", "Pacific", "Etc"})
ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]{1,30}(/[A-Za-z][A-Za-z0-9_+-]{1,30})?$")


@dataclass(frozen=True)
class TeamMember:
    member_id: str
    name: str
    role: str
    email: str | None
    handle: str | None
    timezone: str | None
    reports_to: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {"member_id": self.member_id, "name": self.name, "role": self.role, "email": self.email,
                "handle": self.handle, "timezone": self.timezone, "reports_to": self.reports_to,
                "created_at": self.created_at, "updated_at": self.updated_at}


def _from_row(row: sqlite3.Row) -> TeamMember:
    return TeamMember(row["member_id"], row["name"], row["role"], row["email"], row["handle"], row["timezone"],
                      row["reports_to"], row["created_at"], row["updated_at"])


def _known_zone(name: str) -> bool:
    """An IANA time zone name. Windows has no zone database without the tzdata package, so there the name is checked
    against the IANA naming pattern and known area names instead of the full list."""
    zones = available_timezones()
    if zones:
        return name in zones
    if name in {"UTC", "GMT"}:
        return True
    area, _, rest = name.partition("/")
    return area in ZONE_AREAS and bool(rest) and bool(ZONE_NAME.match(rest))


def _clean(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


class TeamStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self, profile_id: str) -> list[TeamMember]:
        rows = self._db.query("SELECT * FROM team_members WHERE profile_id = ? ORDER BY name COLLATE NOCASE LIMIT ?",
                              (profile_id, MAX_MEMBERS))
        return [_from_row(r) for r in rows]

    def get(self, profile_id: str, member_id: str) -> TeamMember | None:
        row = self._db.query_one("SELECT * FROM team_members WHERE profile_id = ? AND member_id = ?",
                                 (profile_id, member_id))
        return _from_row(row) if row else None

    def _validated(self, profile_id: str, fields: dict[str, str | None], member_id: str | None) -> dict[str, Any]:
        name = (fields.get("name") or "").strip()
        if not 1 <= len(name) <= MAX_NAME:
            raise ValueError(f"A name must be 1 to {MAX_NAME} characters.")
        role = (fields.get("role") or "").strip()
        if len(role) > MAX_ROLE:
            raise ValueError(f"A role must be at most {MAX_ROLE} characters.")
        email, handle, zone = _clean(fields.get("email")), _clean(fields.get("handle")), _clean(fields.get("timezone"))
        if email and not EMAIL.match(email):
            raise ValueError("Enter one plain email address, such as sam@example.com.")
        if handle and not HANDLE.match(handle):
            raise ValueError("A handle can contain letters, digits, '.', '_' and '-' (optionally starting with @).")
        if zone and not _known_zone(zone):
            raise ValueError("Use a time zone name such as Europe/London or Asia/Kolkata.")
        for value in (name, role, email or "", handle or ""):
            kind = find_secret(value)
            if kind:
                raise ValueError(f"This looks like a {kind}; team details never hold passwords or keys.")
        manager = _clean(fields.get("reports_to"))
        if manager:
            if manager == member_id:
                raise ValueError("Someone cannot report to themselves.")
            if self.get(profile_id, manager) is None:
                raise ValueError("The manager must be a member of this team.")
            if member_id and self._reports_up_to(profile_id, manager, member_id):
                raise ValueError("That would make a reporting loop.")
        return {"name": name, "role": role, "email": email, "handle": handle, "timezone": zone,
                "reports_to": manager}

    def _reports_up_to(self, profile_id: str, start: str, target: str) -> bool:
        """True if following 'reports to' from start reaches target."""
        seen: set[str] = set()
        current: str | None = start
        while current and current not in seen:
            if current == target:
                return True
            seen.add(current)
            member = self.get(profile_id, current)
            current = member.reports_to if member else None
        return False

    def create(self, profile_id: str, fields: dict[str, str | None]) -> TeamMember:
        values = self._validated(profile_id, fields, None)
        member_id, now = uuid.uuid4().hex, utc_now()
        self._db.execute("INSERT INTO team_members (member_id, profile_id, name, role, email, handle, timezone,"
                         " reports_to, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (member_id, profile_id, values["name"], values["role"], values["email"], values["handle"],
                          values["timezone"], values["reports_to"], now, now))
        member = self.get(profile_id, member_id)
        if member is None:
            raise RuntimeError("The team member was not saved.")
        return member

    def update(self, profile_id: str, member_id: str, fields: dict[str, str | None]) -> TeamMember | None:
        with self._db.transaction():
            if self.get(profile_id, member_id) is None:
                return None
            values = self._validated(profile_id, fields, member_id)
            self._db.execute("UPDATE team_members SET name=?, role=?, email=?, handle=?, timezone=?, reports_to=?,"
                             " updated_at=? WHERE profile_id=? AND member_id=?",
                             (values["name"], values["role"], values["email"], values["handle"], values["timezone"],
                              values["reports_to"], utc_now(), profile_id, member_id))
        return self.get(profile_id, member_id)

    def delete(self, profile_id: str, member_id: str) -> bool:
        with self._db.transaction():
            if self.get(profile_id, member_id) is None:
                return False
            # people who reported to this member now report to no one, rather than to a missing person
            self._db.execute("UPDATE team_members SET reports_to = NULL WHERE profile_id = ? AND reports_to = ?",
                             (profile_id, member_id))
            self._db.execute("DELETE FROM team_members WHERE profile_id = ? AND member_id = ?", (profile_id, member_id))
        return True

    def describe(self, profile_id: str, member: TeamMember) -> str:
        manager = self.get(profile_id, member.reports_to) if member.reports_to else None
        parts = [member.name + (f", {member.role}" if member.role else "")]
        parts += [f"email {member.email}"] if member.email else []
        parts += [f"handle {member.handle}"] if member.handle else []
        parts += [f"time zone {member.timezone}"] if member.timezone else []
        parts += [f"reports to {manager.name}"] if manager else []
        return "; ".join(parts)

    def mentioned_in(self, profile_id: str, text: str) -> list[TeamMember]:
        """Members whose full name, first name or handle appears in the text as a whole word."""
        lowered = text.lower()
        found = []
        for member in self.list(profile_id):
            names = {member.name.lower(), member.name.split()[0].lower()}
            if member.handle:
                names.add(member.handle.lstrip("@#").lower())
            if any(re.search(rf"(?<![\w@.]){re.escape(n)}(?!\w)", lowered) for n in names if len(n) >= 2):
                found.append(member)
        return found
