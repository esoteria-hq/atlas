-- Every state column has a CHECK, so each is declared in atlas/store/lifecycles.py
-- (docs/adr/2026-11-10-every-lifecycle-is-declared-once.md;
-- .scratch/state-machines/issues/15-unchecked-state-columns.md). SQLite adds a CHECK only by
-- rebuilding the table, so each is rebuilt as 202611031900_skill_review.sql rebuilt approvals:
-- every column in its order, every row with its rowid, its indexes and triggers made again. Each
-- CHECK names every value a release wrote, those no longer written included, so no profile's
-- rows fail it and the release before still writes what it did. The `financial_followed` view
-- and the triggers on other tables that write financial_cards name it by name, so they stay.

-- A Secret request waits until it is saved, declined or ended (`store.secret_requests`).
CREATE TABLE secret_requests_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    task_id TEXT,
    name TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL CHECK (state IN ('waiting', 'saved', 'declined', 'ended')),
    asked_at REAL NOT NULL,
    settled_at REAL
);

INSERT INTO secret_requests_rebuilt
    (rowid, id, session_id, tool_call_id, task_id, name, label, description, state, asked_at,
     settled_at)
SELECT rowid, id, session_id, tool_call_id, task_id, name, label, description, state, asked_at,
    settled_at
FROM secret_requests;

DROP TABLE secret_requests;

PRAGMA legacy_alter_table = ON;
ALTER TABLE secret_requests_rebuilt RENAME TO secret_requests;
PRAGMA legacy_alter_table = OFF;

CREATE INDEX secret_requests_session ON secret_requests(session_id, asked_at);

-- A card's money check (`store.financial`).
CREATE TABLE financial_cards_rebuilt (
    card_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('approval','execution')),
    card_id TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    seed TEXT NOT NULL,
    eligible INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'retry', 'researching', 'assessed', 'ignored', 'stopped',
                         'blocked')),
    session_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at REAL NOT NULL DEFAULT 0,
    error TEXT,
    assessment TEXT,
    assessed_revision INTEGER,
    outcome_id TEXT,
    updated_at REAL NOT NULL DEFAULT 0,
    suppressed INTEGER NOT NULL DEFAULT 0,
    observation_cursor INTEGER NOT NULL DEFAULT 0,
    basis_versions TEXT NOT NULL DEFAULT '{}',
    profile_fingerprint TEXT
);

INSERT INTO financial_cards_rebuilt
    (rowid, card_key, kind, card_id, revision, seed, eligible, state, session_id, attempts,
     retry_at, error, assessment, assessed_revision, outcome_id, updated_at, suppressed,
     observation_cursor, basis_versions, profile_fingerprint)
SELECT rowid, card_key, kind, card_id, revision, seed, eligible, state, session_id, attempts,
    retry_at, error, assessment, assessed_revision, outcome_id, updated_at, suppressed,
    observation_cursor, basis_versions, profile_fingerprint
FROM financial_cards;

DROP TABLE financial_cards;

PRAGMA legacy_alter_table = ON;
ALTER TABLE financial_cards_rebuilt RENAME TO financial_cards;
PRAGMA legacy_alter_table = OFF;

CREATE TRIGGER financial_changed AFTER UPDATE OF state ON financial_cards BEGIN
 INSERT INTO financial_changes(card_key) VALUES(NEW.card_key);
END;

-- How a compaction at one boundary last went (`harness.compression`); `tidied` was written on
-- 2026-10-15 only.
CREATE TABLE compaction_attempts_rebuilt (
    boundary TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL
        CHECK (outcome IN ('started', 'failed', 'summarized', 'applied', 'stale', 'rejected',
                           'pruned', 'tidied')),
    model TEXT NOT NULL,
    before_tokens INTEGER NOT NULL,
    after_tokens INTEGER,
    updated_at REAL NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'threshold',
    coverage_count INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0
);

INSERT INTO compaction_attempts_rebuilt
    (rowid, boundary, session_id, task_id, attempts, outcome, model, before_tokens, after_tokens,
     updated_at, trigger, coverage_count, duration_ms)
SELECT rowid, boundary, session_id, task_id, attempts, outcome, model, before_tokens,
    after_tokens, updated_at, trigger, coverage_count, duration_ms
FROM compaction_attempts;

DROP TABLE compaction_attempts;

PRAGMA legacy_alter_table = ON;
ALTER TABLE compaction_attempts_rebuilt RENAME TO compaction_attempts;
PRAGMA legacy_alter_table = OFF;

-- A demonstration (`store.demonstrations`); generating, draft, saving and saved are from when one
-- became a draft skill Atlas saved, no longer written.
CREATE TABLE demonstrations_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    goal TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK (state IN ('recording', 'captured', 'learning', 'cancelled', 'failed',
                         'generating', 'draft', 'saving', 'saved')),
    started_at REAL NOT NULL,
    deadline REAL NOT NULL,
    detail TEXT,
    partial INTEGER NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '{}',
    draft TEXT NOT NULL DEFAULT '',
    save_intent TEXT NOT NULL DEFAULT '{}',
    proposal_id TEXT,
    proposal_version TEXT,
    proposal_content TEXT,
    saved_skill_id TEXT,
    saved_version TEXT,
    cleanup_pending INTEGER NOT NULL DEFAULT 0,
    test_task_id TEXT,
    test_session_id TEXT
);

INSERT INTO demonstrations_rebuilt
    (rowid, id, session_id, task_id, epoch, goal, state, started_at, deadline, detail, partial,
     evidence, draft, save_intent, proposal_id, proposal_version, proposal_content,
     saved_skill_id, saved_version, cleanup_pending, test_task_id, test_session_id)
SELECT rowid, id, session_id, task_id, epoch, goal, state, started_at, deadline, detail, partial,
    evidence, draft, save_intent, proposal_id, proposal_version, proposal_content,
    saved_skill_id, saved_version, cleanup_pending, test_task_id, test_session_id
FROM demonstrations;

DROP TABLE demonstrations;

PRAGMA legacy_alter_table = ON;
ALTER TABLE demonstrations_rebuilt RENAME TO demonstrations;
PRAGMA legacy_alter_table = OFF;

CREATE INDEX demonstrations_session ON demonstrations(session_id, started_at);
