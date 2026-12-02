-- Event-only routines have no scheduled time; accepted dependencies name their event source.
CREATE TABLE routines_rebuilt (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    instruction TEXT NOT NULL,
    schedule TEXT,
    timezone TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    next_at REAL,
    max_delay_seconds INTEGER NOT NULL DEFAULT 3600,
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    requirements_json TEXT NOT NULL DEFAULT '{}',
    monitoring_json TEXT NOT NULL DEFAULT 'null',
    workflow_json TEXT NOT NULL DEFAULT 'null',
    CHECK (schedule IS NOT NULL OR next_at IS NOT NULL OR enabled=0
        OR requirements_json LIKE '%linear.issue:%')
);
INSERT INTO routines_rebuilt
    (id,name,instruction,schedule,timezone,enabled,next_at,max_delay_seconds,deleted,
     created_at,revision,requirements_json,monitoring_json,workflow_json)
SELECT id,name,instruction,schedule,timezone,enabled,next_at,max_delay_seconds,deleted,
    created_at,revision,requirements_json,monitoring_json,workflow_json FROM routines;
DROP TABLE routines;
ALTER TABLE routines_rebuilt RENAME TO routines;
CREATE TABLE routine_proposals_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT,
    definition TEXT NOT NULL,
    expected_revision INTEGER,
    next_at REAL,
    state TEXT NOT NULL CHECK(state IN ('pending','accepted','cancelled','superseded')),
    routine_id TEXT,
    created_at REAL NOT NULL,
    checks_json TEXT NOT NULL DEFAULT '[]'
);
INSERT INTO routine_proposals_rebuilt
    (id,session_id,definition,expected_revision,next_at,state,routine_id,created_at,checks_json)
SELECT id,session_id,definition,expected_revision,next_at,state,routine_id,created_at,checks_json
FROM routine_proposals;
DROP TABLE routine_proposals;
ALTER TABLE routine_proposals_rebuilt RENAME TO routine_proposals;
