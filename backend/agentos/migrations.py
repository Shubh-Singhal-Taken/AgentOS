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
    (
        4,
        """
        CREATE VIRTUAL TABLE memory_vectors USING vec0(
            item_id TEXT PRIMARY KEY, profile_id TEXT PARTITION KEY, embedding FLOAT[384] distance_metric=cosine
        );
        CREATE TRIGGER memory_vectors_invalidate AFTER UPDATE OF content ON memory_items
        BEGIN
            DELETE FROM memory_vectors WHERE item_id=OLD.item_id AND profile_id=OLD.profile_id;
        END;
        CREATE TRIGGER memory_vectors_delete AFTER DELETE ON memory_items
        BEGIN
            DELETE FROM memory_vectors WHERE item_id=OLD.item_id AND profile_id=OLD.profile_id;
        END;
        """,
    ),
    (
        5,
        """
        -- Typed GoalInterpretation persisted per run; NULL keeps pre-W02 runs compatible.
        ALTER TABLE runs ADD COLUMN interpretation_json TEXT;
        """,
    ),
    (
        6,
        """
        -- Explicit bounded recovery history; original steps remain visible with supersession metadata.
        CREATE TABLE replans (
            attempt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
            attempt INTEGER NOT NULL, trigger_step_key TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
            affected_keys_json TEXT NOT NULL, allowed_keys_json TEXT NOT NULL,
            replacement_keys_json TEXT NOT NULL DEFAULT '[]', error_json TEXT,
            created_at TEXT NOT NULL, finished_at TEXT, exhausted_at TEXT,
            UNIQUE(run_id, attempt)
        );
        CREATE INDEX idx_replans_run ON replans(run_id, attempt);
        ALTER TABLE plan_steps ADD COLUMN replan_id TEXT;
        ALTER TABLE plan_steps ADD COLUMN superseded_by TEXT;
        CREATE INDEX idx_plan_steps_replan ON plan_steps(replan_id);
        """,
    ),
    (
        7,
        """
        -- W05-A durable limits and actual consumption. NULL token values mean usage was not reported.
        ALTER TABLE runs ADD COLUMN active_time_limit_seconds INTEGER NOT NULL DEFAULT 600;
        ALTER TABLE runs ADD COLUMN tool_call_limit INTEGER NOT NULL DEFAULT 30;
        ALTER TABLE runs ADD COLUMN token_budget INTEGER DEFAULT 100000;
        ALTER TABLE runs ADD COLUMN active_time_ms INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE runs ADD COLUMN tool_call_count INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE runs ADD COLUMN input_tokens INTEGER;
        ALTER TABLE runs ADD COLUMN output_tokens INTEGER;
        ALTER TABLE runs ADD COLUMN total_tokens INTEGER;
        ALTER TABLE runs ADD COLUMN llm_call_count INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE runs ADD COLUMN token_usage_available INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE runs ADD COLUMN replan_count INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE runs ADD COLUMN limit_reason TEXT;
        ALTER TABLE runs ADD COLUMN active_started_at TEXT;
        ALTER TABLE runs ADD COLUMN queue_requested_at TEXT;
        CREATE INDEX idx_runs_active_status ON runs(status);
        CREATE INDEX idx_runs_resource_queue ON runs(status, queue_requested_at);
        """,
    ),
    (
        8,
        """
        -- W05-B: one record per real attempt at a side effect, keyed by run, step and approved payload hash, so a lost
        -- response is recovered by checking the app instead of acting twice. detail_json holds safe metadata only.
        CREATE TABLE action_attempts (
            attempt_id      TEXT PRIMARY KEY,
            idempotency_key TEXT NOT NULL,
            run_id          TEXT NOT NULL,
            step_key        TEXT NOT NULL,
            tool            TEXT NOT NULL,
            payload_hash    TEXT NOT NULL,
            approval_id     TEXT,
            status          TEXT NOT NULL CHECK (status IN ('started', 'succeeded', 'failed', 'uncertain', 'recovered')),
            external_ref    TEXT,
            detail_json     TEXT NOT NULL DEFAULT '{}',
            started_at      TEXT NOT NULL,
            finished_at     TEXT
        );
        CREATE INDEX idx_action_attempts_key ON action_attempts(idempotency_key, started_at);
        CREATE INDEX idx_action_attempts_run ON action_attempts(run_id, step_key);
        ALTER TABLE approvals ADD COLUMN reissued_from TEXT;
        """,
    ),
    (
        9,
        """
        -- W06: a person's decision about a recommended goal. goal_key is a hash of the normalised goal text, so the
        -- goal itself is not copied here. snoozed_until is NULL for a dismissal.
        CREATE TABLE recommendation_states (
            profile_id    TEXT NOT NULL REFERENCES profiles(profile_id),
            goal_key      TEXT NOT NULL,
            state         TEXT NOT NULL CHECK (state IN ('dismissed', 'snoozed')),
            snoozed_until TEXT,
            updated_at    TEXT NOT NULL,
            PRIMARY KEY (profile_id, goal_key)
        );
        """,
    ),
    (
        10,
        """
        -- W06: agent-written memory waits as a suggestion until the person confirms it ('active' rows only are recalled);
        -- earlier versions of an item; which items each run's planning used; and structured team members.
        ALTER TABLE memory_items ADD COLUMN status TEXT NOT NULL DEFAULT 'active';
        CREATE INDEX idx_memory_status ON memory_items(profile_id, status);
        CREATE TABLE memory_versions (
            version_id TEXT PRIMARY KEY,
            item_id    TEXT NOT NULL,
            profile_id TEXT NOT NULL,
            type       TEXT NOT NULL,
            content    TEXT NOT NULL,
            change     TEXT NOT NULL CHECK (change IN ('updated', 'restored')),
            saved_at   TEXT NOT NULL
        );
        CREATE INDEX idx_memory_versions_item ON memory_versions(profile_id, item_id, saved_at);
        -- Forgetting an item forgets its history too.
        CREATE TRIGGER memory_versions_forget AFTER DELETE ON memory_items
        BEGIN
            DELETE FROM memory_versions WHERE item_id = OLD.item_id AND profile_id = OLD.profile_id;
        END;
        CREATE TABLE memory_usage (
            run_id     TEXT NOT NULL,
            item_id    TEXT NOT NULL,
            profile_id TEXT NOT NULL,
            used_at    TEXT NOT NULL,
            PRIMARY KEY (run_id, item_id)
        );
        CREATE INDEX idx_memory_usage_item ON memory_usage(profile_id, item_id);
        CREATE TABLE team_members (
            member_id  TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
            name       TEXT NOT NULL,
            role       TEXT NOT NULL DEFAULT '',
            email      TEXT,
            handle     TEXT,
            timezone   TEXT,
            reports_to TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_team_profile ON team_members(profile_id, name);
        """,
    ),
    (
        11,
        """
        -- W07: every saved governance policy, kept as an append-only history. The current policy stays in settings;
        -- the existing one becomes version 1. changed_by has no foreign key so history outlives a deleted profile.
        CREATE TABLE policy_versions (
            version       INTEGER PRIMARY KEY AUTOINCREMENT,
            policy_json   TEXT NOT NULL,
            changed_by    TEXT,
            changed_at    TEXT NOT NULL,
            restored_from INTEGER
        );
        INSERT INTO policy_versions (policy_json, changed_by, changed_at)
            SELECT value_json, NULL, updated_at FROM settings WHERE key = 'governance.policy';
        CREATE TRIGGER policy_versions_no_update BEFORE UPDATE ON policy_versions
        BEGIN
            SELECT RAISE(ABORT, 'policy_versions is append-only');
        END;
        CREATE TRIGGER policy_versions_no_delete BEFORE DELETE ON policy_versions
        BEGIN
            SELECT RAISE(ABORT, 'policy_versions is append-only');
        END;
        """,
    ),
    (
        12,
        """
        -- Contextual (working) memory: conversation threads for the Home screen and the hotkey overlay. A turn holds the
        -- user's goal or the agent's reply plus bounded excerpts of what was captured with it (context_json). run_id has
        -- no foreign key: deleting a run only clears the link, the user's own words stay. Turns expire after a week.
        CREATE TABLE threads (
            thread_id      TEXT PRIMARY KEY,
            profile_id     TEXT NOT NULL REFERENCES profiles(profile_id),
            surface        TEXT NOT NULL CHECK (surface IN ('home', 'overlay')),
            title          TEXT,
            created_at     TEXT NOT NULL,
            last_active_at TEXT NOT NULL
        );
        CREATE INDEX idx_threads_profile ON threads(profile_id, last_active_at);
        CREATE TABLE thread_turns (
            turn_id      TEXT PRIMARY KEY,
            thread_id    TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
            profile_id   TEXT NOT NULL,
            seq          INTEGER NOT NULL,
            role         TEXT NOT NULL CHECK (role IN ('user', 'agent')),
            content      TEXT NOT NULL,
            run_id       TEXT,
            context_json TEXT NOT NULL DEFAULT '[]',
            created_at   TEXT NOT NULL,
            UNIQUE (thread_id, seq)
        );
        CREATE INDEX idx_thread_turns_run ON thread_turns(run_id);
        CREATE INDEX idx_thread_turns_created ON thread_turns(created_at);
        """,
    ),
    (
        13,
        """
        -- A run started without anyone pressing Run (the morning brief) may only use the tools listed here, as a JSON
        -- array; the executor refuses anything else, including steps added later by recovery replanning. NULL for
        -- every run a person started.
        ALTER TABLE runs ADD COLUMN unattended_tools_json TEXT;
        """,
    ),
    (
        14,
        """
        -- Graph memory (P1 task history, P2 people and projects from the person's apps and team directory).
        -- Relations are bi-temporal: valid_from/valid_to say when a fact held, recorded_at/expired_at when AgentOS
        -- learned it and when it stopped believing it. A contradicted fact is closed, never deleted. One current row
        -- per (src, relation, dst).
        CREATE TABLE memory_entities (
            entity_id    TEXT PRIMARY KEY,
            profile_id   TEXT NOT NULL REFERENCES profiles(profile_id),
            kind         TEXT NOT NULL CHECK (kind IN ('person', 'project', 'meeting', 'channel', 'file', 'app', 'task',
                                                       'topic', 'tool')),
            key          TEXT NOT NULL,
            name         TEXT NOT NULL,
            detail       TEXT,
            trust        TEXT NOT NULL CHECK (trust IN ('observed', 'suggested', 'confirmed')),
            created_at   TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            UNIQUE (profile_id, kind, key)
        );
        CREATE INDEX idx_entities_seen ON memory_entities(profile_id, last_seen_at);
        CREATE TABLE memory_edges (
            edge_id      TEXT PRIMARY KEY,
            profile_id   TEXT NOT NULL,
            src_id       TEXT NOT NULL REFERENCES memory_entities(entity_id) ON DELETE CASCADE,
            relation     TEXT NOT NULL,
            dst_id       TEXT NOT NULL REFERENCES memory_entities(entity_id) ON DELETE CASCADE,
            trust        TEXT NOT NULL CHECK (trust IN ('observed', 'suggested', 'confirmed')),
            valid_from   TEXT NOT NULL,
            valid_to     TEXT,
            recorded_at  TEXT NOT NULL,
            expired_at   TEXT,
            last_seen_at TEXT NOT NULL
        );
        CREATE INDEX idx_edges_src ON memory_edges(profile_id, src_id, relation);
        CREATE INDEX idx_edges_dst ON memory_edges(profile_id, dst_id, relation);
        CREATE UNIQUE INDEX idx_edges_current ON memory_edges(src_id, relation, dst_id)
            WHERE valid_to IS NULL AND expired_at IS NULL;
        -- Which sources observed each entity or relation (team:<member>, run:<run>). Removing a source's observations
        -- removes whatever nothing else observed; forgetting an entity or relation removes its observations.
        CREATE TABLE memory_provenance (
            target_id   TEXT NOT NULL,
            profile_id  TEXT NOT NULL,
            source      TEXT NOT NULL,
            run_id      TEXT,
            observed_at TEXT NOT NULL,
            name        TEXT,  -- what this source called an entity; the entity's name is worked out from these
            detail      TEXT,
            PRIMARY KEY (target_id, source)
        );
        CREATE INDEX idx_provenance_run ON memory_provenance(run_id);
        CREATE INDEX idx_provenance_source ON memory_provenance(profile_id, source);
        CREATE TRIGGER memory_entities_forget AFTER DELETE ON memory_entities
        BEGIN
            DELETE FROM memory_provenance WHERE target_id = OLD.entity_id;
        END;
        CREATE TRIGGER memory_edges_forget AFTER DELETE ON memory_edges
        BEGIN
            DELETE FROM memory_provenance WHERE target_id = OLD.edge_id;
        END;
        -- Runs already turned into graph facts, and when they had finished then: a run that finishes again after a
        -- retry is projected again.
        CREATE TABLE memory_graph_runs (
            run_id       TEXT PRIMARY KEY,
            profile_id   TEXT NOT NULL,
            finished_at  TEXT,
            projected_at TEXT NOT NULL
        );
        -- What the person told AgentOS to forget, as a SHA-256 of kind and key (never the name or address), so no
        -- later run, retry or directory sync learns it again.
        CREATE TABLE memory_forgotten (
            profile_id   TEXT NOT NULL,
            key_sha256   TEXT NOT NULL,
            forgotten_at TEXT NOT NULL,
            PRIMARY KEY (profile_id, key_sha256)
        );
        """,
    ),
]
