-- Add 'proactiveResearcher' to tasks.subagent_type for bounded read-only proactive research helpers.
-- SQLite changes a CHECK only by rebuilding the table; every column keeps its exact place
-- (including round_work), its indexes are made again, and financial_source_direction is preserved.
DROP TRIGGER financial_source_direction;
CREATE TABLE tasks_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    instruction TEXT NOT NULL,
    trigger TEXT NOT NULL,
    toolset TEXT NOT NULL,
    parent_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    delegation_key TEXT UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('ready','running','waiting','completed','failed','stopped')),
    wait_reason TEXT,
    result TEXT NOT NULL DEFAULT '',
    stop_requested INTEGER NOT NULL DEFAULT 0,
    owner TEXT,
    epoch INTEGER NOT NULL DEFAULT 0,
    lease_until REAL NOT NULL DEFAULT 0,
    iterations INTEGER NOT NULL DEFAULT 0,
    spent_usd REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    superseded INTEGER NOT NULL DEFAULT 0,
    last_notice TEXT,
    queue_order INTEGER NOT NULL DEFAULT 0,
    paused_by_routine TEXT,
    batch INTEGER,
    reported INTEGER NOT NULL DEFAULT 0,
    reporting INTEGER NOT NULL DEFAULT 0,
    calls_since_direction INTEGER NOT NULL DEFAULT 0,
    parent_told TEXT NOT NULL DEFAULT '',
    spend_cap_usd REAL CHECK (spend_cap_usd IS NULL OR spend_cap_usd >= 0),
    subagent_type TEXT CHECK (subagent_type IN (
        'executor', 'knowledgeWork', 'computerUse', 'userComputerUse',
        'watchVideo', 'videoReview', 'listenAudio', 'clone', 'proactiveResearcher',
        'routineRun', 'openItemCheck', 'brief', 'financial'
    )),
    description TEXT NOT NULL DEFAULT '',
    readonly INTEGER NOT NULL DEFAULT 0 CHECK (readonly IN (0, 1)),
    round_work INTEGER NOT NULL DEFAULT 0
);
INSERT INTO tasks_rebuilt SELECT * FROM tasks;
DROP TABLE tasks;
ALTER TABLE tasks_rebuilt RENAME TO tasks;
CREATE INDEX tasks_session ON tasks(session_id,created_at);
CREATE INDEX tasks_ready ON tasks(status,lease_until);
CREATE INDEX tasks_parent ON tasks(parent_id);
CREATE TRIGGER financial_source_direction AFTER INSERT ON task_authority BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE ((kind='execution' AND card_id=NEW.task_id) OR
 (kind='approval' AND card_id IN (SELECT a.id FROM approvals a JOIN tasks t ON t.session_id=a.session_id WHERE t.id=NEW.task_id)))
 AND card_key IN (SELECT card_key FROM financial_followed);
END;
