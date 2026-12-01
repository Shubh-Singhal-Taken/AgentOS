"""Numbered schema migrations, applied in order at start-up. Never edit a released migration; add a new one."""

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE profiles (
            profile_id   TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            role         TEXT NOT NULL CHECK (role IN ('admin', 'member', 'auditor')),
            created_at   TEXT NOT NULL
        );

        CREATE TABLE runs (
            run_id              TEXT PRIMARY KEY,
            profile_id          TEXT NOT NULL REFERENCES profiles(profile_id),
            goal_text           TEXT NOT NULL,
            status              TEXT NOT NULL,
            summary             TEXT,
            clarifications_json TEXT NOT NULL DEFAULT '[]',
            pending_question    TEXT,
            errors_json         TEXT NOT NULL DEFAULT '[]',
            error_class         TEXT,
            created_at          TEXT NOT NULL,
            updated_at          TEXT NOT NULL
        );
        CREATE INDEX idx_runs_profile ON runs(profile_id, created_at);

        CREATE TABLE plan_steps (
            run_id            TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
            step_key          TEXT NOT NULL,
            ordinal           INTEGER NOT NULL,
            title             TEXT NOT NULL,
            agent             TEXT NOT NULL,
            tool              TEXT,
            args_json         TEXT NOT NULL,
            depends_on_json   TEXT NOT NULL,
            expected_outcome  TEXT NOT NULL,
            risk_tier         TEXT NOT NULL CHECK (risk_tier IN ('read', 'write', 'high_impact', 'blocked')),
            requires_approval INTEGER NOT NULL,
            status            TEXT NOT NULL DEFAULT 'pending',
            result_json       TEXT,
            PRIMARY KEY (run_id, step_key)
        );

        CREATE TABLE approvals (
            approval_id  TEXT PRIMARY KEY,
            run_id       TEXT NOT NULL REFERENCES runs(run_id),
            step_key     TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            status       TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'invalidated')),
            requested_at TEXT NOT NULL,
            expires_at   TEXT NOT NULL,
            decided_at   TEXT,
            decided_by   TEXT REFERENCES profiles(profile_id),
            reason       TEXT
        );
        CREATE INDEX idx_approvals_status ON approvals(status, requested_at);

        CREATE TABLE tool_calls (
            call_id     TEXT PRIMARY KEY,
            run_id      TEXT NOT NULL REFERENCES runs(run_id),
            step_key    TEXT NOT NULL,
            tool        TEXT NOT NULL,
            args_hash   TEXT NOT NULL,
            status      TEXT NOT NULL,
            started_at  TEXT NOT NULL,
            finished_at TEXT,
            result_json TEXT,
            error_json  TEXT
        );

        CREATE TABLE memory_items (
            item_id    TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
            type       TEXT NOT NULL CHECK (type IN ('preference', 'project', 'team', 'episode', 'feedback')),
            content    TEXT NOT NULL,
            source     TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_memory_profile ON memory_items(profile_id, type);

        -- Append-only and hash-chained. No foreign keys: the audit trail must outlive the rows it describes.
        CREATE TABLE audit_events (
            seq          INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id     TEXT NOT NULL UNIQUE,
            ts           TEXT NOT NULL,
            actor        TEXT NOT NULL,
            profile_id   TEXT,
            run_id       TEXT,
            event_type   TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            prev_hash    TEXT NOT NULL,
            hash         TEXT NOT NULL
        );
        CREATE INDEX idx_audit_run ON audit_events(run_id, seq);

        CREATE TABLE settings (
            key        TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        -- The audit log is append-only: the database itself refuses edits and deletes. Someone with direct access to
        -- the file can still drop these triggers, which is why the hash chain is verified as well.
        CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit_events is append-only');
        END;
        CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit_events is append-only');
        END;
        """,
    ),
    (
        3,
        """
        -- Day 2: execution. Step results, errors and timing; the run's final report; edited approvals.
        ALTER TABLE plan_steps ADD COLUMN summary TEXT;
        ALTER TABLE plan_steps ADD COLUMN verification TEXT;
        ALTER TABLE plan_steps ADD COLUMN error_json TEXT;
        ALTER TABLE plan_steps ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE plan_steps ADD COLUMN started_at TEXT;
        ALTER TABLE plan_steps ADD COLUMN finished_at TEXT;

        ALTER TABLE runs ADD COLUMN final_report_json TEXT;
        ALTER TABLE runs ADD COLUMN started_at TEXT;
        ALTER TABLE runs ADD COLUMN finished_at TEXT;

        ALTER TABLE approvals ADD COLUMN edited_from TEXT;
        CREATE INDEX idx_approvals_run ON approvals(run_id, step_key);
        CREATE INDEX idx_tool_calls_run ON tool_calls(run_id, step_key);
        """,
    ),
]
