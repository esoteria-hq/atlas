-- Cards retain a communication identity even when no routine originated the work.
CREATE TABLE execution_cards_new (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 routine_id TEXT REFERENCES routines(id),
 title TEXT NOT NULL,
 scheduled_at REAL NOT NULL,
 discussion_session_id TEXT,
 definition_json TEXT NOT NULL DEFAULT '{}',
 memory_scope TEXT NOT NULL DEFAULT '',
 visible INTEGER NOT NULL DEFAULT 0 CHECK (visible IN (0,1)),
 deliver_at REAL,
 delivery_paused INTEGER NOT NULL DEFAULT 0 CHECK (delivery_paused IN (0,1)),
 origin_kind TEXT NOT NULL DEFAULT 'routine' CHECK (origin_kind IN ('routine','event','connection','check','rep')),
 origin_id TEXT NOT NULL DEFAULT '',
 category TEXT NOT NULL DEFAULT 'answer' CHECK (category IN ('grow','save','answer')),
 category_reason TEXT NOT NULL DEFAULT ''
);
INSERT INTO execution_cards_new
 SELECT task_id,routine_id,title,scheduled_at,discussion_session_id,definition_json,memory_scope,
 visible,deliver_at,delivery_paused,'routine',routine_id,'answer','' FROM execution_cards;
DROP TABLE execution_cards;
ALTER TABLE execution_cards_new RENAME TO execution_cards;
