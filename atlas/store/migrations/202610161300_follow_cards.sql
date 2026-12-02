-- A card for something Atlas follows with no run of its own (an offer, a promise, a job, an Open
-- item past its deadline: `stuck_cards.raise_card`) has its own origin kind, `follow`, apart from
-- an Open item check's run (`check`). SQLite changes a CHECK only by rebuilding the table; every
-- column keeps its place, since `execution_cards.Card` reads them in order.
CREATE TABLE execution_cards_rebuilt (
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
 origin_kind TEXT NOT NULL DEFAULT 'routine'
  CHECK (origin_kind IN ('routine','event','connection','check','follow','rep')),
 origin_id TEXT NOT NULL DEFAULT '',
 category TEXT NOT NULL DEFAULT 'answer' CHECK (category IN ('grow','save','answer')),
 category_reason TEXT NOT NULL DEFAULT '',
 communication TEXT,
 communication_refs TEXT NOT NULL DEFAULT '{}',
 shown_at REAL
);
INSERT INTO execution_cards_rebuilt SELECT * FROM execution_cards;
DROP TABLE execution_cards;
ALTER TABLE execution_cards_rebuilt RENAME TO execution_cards;
CREATE INDEX execution_cards_by_routine ON execution_cards(routine_id,scheduled_at);
UPDATE execution_cards SET origin_kind='follow' WHERE origin_kind='check' AND routine_id IS NULL;
