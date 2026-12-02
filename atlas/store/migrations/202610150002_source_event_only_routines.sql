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
    delivery TEXT NOT NULL DEFAULT 'deliverable' CHECK(delivery IN ('updates','deliverable','reminder')),
    deliver_at REAL,
    follows_rep INTEGER NOT NULL DEFAULT 1,
    CHECK (schedule IS NOT NULL OR next_at IS NOT NULL OR enabled=0
        OR requirements_json LIKE '%linear.issue:%'
        OR requirements_json LIKE '%custom.webhook%'
        OR json_array_length(json_extract(requirements_json,'$.event_selectors'))>0
        OR id IN ('brief:morning','brief:pre','brief:post'))
);
INSERT INTO routines_rebuilt
    (id,name,instruction,schedule,timezone,enabled,next_at,max_delay_seconds,deleted,
     created_at,revision,requirements_json,monitoring_json,workflow_json,follows_rep,delivery,deliver_at)
SELECT id,name,instruction,schedule,timezone,enabled,next_at,max_delay_seconds,deleted,
    created_at,revision,requirements_json,monitoring_json,workflow_json,follows_rep,delivery,deliver_at FROM routines;
DROP TABLE routines;
ALTER TABLE routines_rebuilt RENAME TO routines;
