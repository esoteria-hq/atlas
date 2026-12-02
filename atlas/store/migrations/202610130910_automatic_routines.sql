-- Derived schedules retain authority and origins independently of disposable chats.
CREATE TABLE routine_automation (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id),
 subject TEXT NOT NULL,
 reason TEXT NOT NULL,
 goal TEXT NOT NULL,
 scope_json TEXT NOT NULL,
 match_key TEXT NOT NULL,
 explicit_timing INTEGER NOT NULL DEFAULT 0 CHECK (explicit_timing IN (0,1)),
 completion_condition TEXT NOT NULL DEFAULT '',
 until_at REAL,
 unbounded INTEGER NOT NULL DEFAULT 0 CHECK (unbounded IN (0,1)),
 state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active','paused','stopped','completed','expired'))
);
CREATE INDEX automatic_routine_matches ON routine_automation(match_key);
CREATE UNIQUE INDEX one_active_matching_routine ON routine_automation(match_key) WHERE state='active';
CREATE TABLE routine_origins (
 routine_id TEXT NOT NULL REFERENCES routines(id),
 creator_task_id TEXT NOT NULL,
 owner_task_id TEXT NOT NULL,
 source_routine_id TEXT REFERENCES routines(id),
 dispatch_key TEXT NOT NULL UNIQUE,
 request TEXT NOT NULL,
 trigger TEXT NOT NULL,
 created_at REAL NOT NULL,
 PRIMARY KEY (routine_id,creator_task_id)
);
CREATE INDEX derived_routines_by_creator ON routine_origins(creator_task_id);
CREATE INDEX derived_routines_by_parent ON routine_origins(source_routine_id);
