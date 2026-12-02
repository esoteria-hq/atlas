-- Retain routine headings and scoped discussions independently of configuration changes.
CREATE TABLE execution_cards (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 routine_id TEXT NOT NULL REFERENCES routines(id),
 title TEXT NOT NULL,
 scheduled_at REAL NOT NULL,
 discussion_session_id TEXT,
 definition_json TEXT NOT NULL DEFAULT '{}'
);
INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at)
 SELECT rr.task_id,rr.routine_id,r.name,rr.scheduled_at FROM routine_runs rr
 JOIN routines r ON r.id=rr.routine_id WHERE rr.task_id IS NOT NULL;
CREATE TABLE execution_followups (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 execution_id TEXT NOT NULL REFERENCES execution_cards(task_id) ON DELETE CASCADE
);
