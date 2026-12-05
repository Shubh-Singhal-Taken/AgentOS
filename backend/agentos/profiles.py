"""Local profiles. Each profile has a role and its own memory. Profiles separate people sharing one Windows
account; they are not a security boundary against someone who controls that Windows account.
"""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any

from agentos.db import Database, utc_now
from agentos.governance import Role

MAX_NAME_LENGTH = 60


@dataclass(frozen=True)
class Profile:
    profile_id: str
    display_name: str
    role: Role
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {"profile_id": self.profile_id, "display_name": self.display_name, "role": self.role.value,
                "created_at": self.created_at}


def _from_row(row: sqlite3.Row) -> Profile:
    return Profile(row["profile_id"], row["display_name"], Role(row["role"]), row["created_at"])


class ProfileStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, display_name: str, role: Role) -> Profile:
        name = display_name.strip()
        if not name or len(name) > MAX_NAME_LENGTH:
            raise ValueError(f"Display name must be 1 to {MAX_NAME_LENGTH} characters.")
        profile = Profile(uuid.uuid4().hex, name, role, utc_now())
        self.db.execute(
            "INSERT INTO profiles (profile_id, display_name, role, created_at) VALUES (?, ?, ?, ?)",
            (profile.profile_id, profile.display_name, profile.role.value, profile.created_at),
        )
        return profile

    def get(self, profile_id: str) -> Profile | None:
        row = self.db.query_one("SELECT * FROM profiles WHERE profile_id = ?", (profile_id,))
        return _from_row(row) if row else None

    def list(self) -> list[Profile]:
        return [_from_row(r) for r in self.db.query("SELECT * FROM profiles ORDER BY created_at")]

    def count(self) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM profiles")
        return int(row["n"]) if row else 0

    def set_role(self, profile_id: str, role: Role) -> Profile:
        """Change a profile's role. The last Admin cannot be demoted: someone must always be able to manage AgentOS."""
        with self.db.transaction():
            current = self.get(profile_id)
            if current is None:
                raise LookupError("No profile with that ID.")
            if current.role is Role.ADMIN and role is not Role.ADMIN:
                admins = self.db.query_one("SELECT COUNT(*) AS n FROM profiles WHERE role = 'admin'")
                if admins is not None and int(admins["n"]) <= 1:
                    raise ValueError("This is the only Admin. Make another profile an Admin first.")
            self.db.execute("UPDATE profiles SET role = ? WHERE profile_id = ?", (role.value, profile_id))
        return Profile(current.profile_id, current.display_name, role, current.created_at)
