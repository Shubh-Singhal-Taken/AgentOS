"""SQLite storage: one database per user (Windows: %APPDATA%\\AgentOS; Linux: $XDG_DATA_HOME/agentos), WAL mode,
numbered migrations.

A single connection is shared behind a re-entrant lock; FastAPI runs sync endpoints in a thread pool.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentos.migrations import MIGRATIONS
from agentos.embeddings import Embedder, LOCAL_MODEL
import sqlite_vec

DB_FILENAME = "agentos.sqlite3"
BUSY_TIMEOUT_MS = 5000
IN_MEMORY = ":memory:"

Params = Sequence[Any]


def utc_now() -> str:
    """ISO-8601 UTC timestamp with milliseconds, e.g. 2026-12-02T10:15:30.123Z."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _xdg_data_home() -> Path:
    """$XDG_DATA_HOME, or ~/.local/share when it is unset or not absolute (as the XDG Base Directory spec says)."""
    value = os.environ.get("XDG_DATA_HOME", "")
    return Path(value) if value and os.path.isabs(value) else Path.home() / ".local" / "share"


def default_data_dir(*, platform: str | None = None) -> Path:
    """AGENTOS_DATA_DIR if set. On Windows %APPDATA%\\AgentOS\\data: a subfolder, because Electron keeps its own browser
    caches in %APPDATA%\\AgentOS. Elsewhere $XDG_DATA_HOME/agentos (normally ~/.local/share/agentos)."""
    override = os.environ.get("AGENTOS_DATA_DIR")
    if override:
        return Path(override)
    if (platform or sys.platform) == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / "AgentOS" / "data"
    return _xdg_data_home() / "agentos"


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.embedder: Embedder | None = None
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.enable_load_extension(True)
        try:
            sqlite_vec.load(self._conn)
        finally:
            self._conn.enable_load_extension(False)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        if path != IN_MEMORY:
            self._conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    @classmethod
    def in_memory(cls) -> Database:
        return cls(IN_MEMORY)

    @classmethod
    def open_default(cls) -> Database:
        data_dir = default_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        db = cls(str(data_dir / DB_FILENAME))
        db.embedder = LOCAL_MODEL
        return db

    def execute(self, sql: str, params: Params = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE ... COMMIT, rolled back on any error. Nested calls join the outer transaction."""
        with self._lock:
            if self._conn.in_transaction:
                yield self._conn
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                if self._conn.in_transaction:  # also covers a failed COMMIT, so no transaction is left open
                    self._conn.execute("ROLLBACK")
                raise

    def schema_version(self) -> int:
        row = self.query_one("SELECT MAX(version) AS v FROM schema_migrations")
        return int(row["v"] or 0) if row else 0

    def migrate(self) -> int:
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            current = self.schema_version()
            for version, sql in MIGRATIONS:
                if version <= current:
                    continue
                try:
                    self._conn.executescript(
                        f"BEGIN;\n{sql}\nINSERT INTO schema_migrations (version, applied_at)"
                        f" VALUES ({version}, '{utc_now()}');\nCOMMIT;"
                    )
                except sqlite3.Error:
                    if self._conn.in_transaction:
                        self._conn.execute("ROLLBACK")
                    raise
            return self.schema_version()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
