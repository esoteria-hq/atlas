CREATE TABLE routine_memory (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id),
 scope TEXT NOT NULL DEFAULT '',
 previous_result TEXT NOT NULL DEFAULT '',
 previous_task_id TEXT,
 last_success_at REAL,
 progress_json TEXT NOT NULL DEFAULT '{}'
);
ALTER TABLE execution_cards ADD COLUMN memory_scope TEXT NOT NULL DEFAULT '';
CREATE TABLE routine_progress (
 task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id),
 progress_json TEXT NOT NULL DEFAULT '{}',
 quiet INTEGER NOT NULL DEFAULT 0
);
ALTER TABLE routines ADD COLUMN monitoring_json TEXT NOT NULL DEFAULT 'null';
ALTER TABLE routine_memory ADD COLUMN observed_snapshot TEXT;
ALTER TABLE routine_memory ADD COLUMN handled_snapshot TEXT;
ALTER TABLE routine_progress ADD COLUMN observation TEXT;

CREATE INDEX execution_cards_by_routine ON execution_cards(routine_id,scheduled_at);
