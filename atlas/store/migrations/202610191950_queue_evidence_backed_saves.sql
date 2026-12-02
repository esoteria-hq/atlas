-- Temporary read receipts bind exact excerpts; accepted saves retain only their supporting words.
CREATE TABLE knowledge_sources (
    ordinal INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    root_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    account TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    resource TEXT NOT NULL,
    kind TEXT NOT NULL,
    author TEXT NOT NULL,
    source_date REAL,
    observed_at REAL NOT NULL,
    revision TEXT NOT NULL,
    content TEXT NOT NULL,
    message_key TEXT NOT NULL DEFAULT ''
);
CREATE INDEX knowledge_sources_expiry ON knowledge_sources(observed_at);
CREATE TABLE knowledge_saves (
    id TEXT PRIMARY KEY,
    dedupe TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    source TEXT NOT NULL,
    request TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','applied','no_change','rejected','deferred')),
    result TEXT NOT NULL DEFAULT '{}',
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at REAL NOT NULL,
    created_at REAL NOT NULL,
    completed_at REAL,
    problem TEXT
);
CREATE INDEX knowledge_saves_pending ON knowledge_saves(status,retry_at);
INSERT INTO jobs(id,kind,every_seconds,next_run_at) VALUES('knowledge.save','knowledge.save',5,253402300799);

CREATE TABLE knowledge_changes (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    revision INTEGER NOT NULL DEFAULT 0
);
INSERT INTO knowledge_changes(singleton) VALUES(1);
CREATE TRIGGER knowledge_applied AFTER UPDATE OF status ON knowledge_saves
WHEN NEW.status='applied' AND OLD.status<>'applied'
BEGIN
    UPDATE knowledge_changes SET revision=revision+1 WHERE singleton=1;
END;
