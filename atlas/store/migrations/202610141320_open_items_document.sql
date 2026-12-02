-- Unfinished outcomes retain their current stage and a resolution/evidence trail.
CREATE TABLE open_items (
 id TEXT PRIMARY KEY,
 goal_key TEXT NOT NULL UNIQUE,
 text TEXT NOT NULL,
 done_when TEXT NOT NULL,
 next TEXT NOT NULL,
 waiting_on TEXT NOT NULL CHECK (waiting_on IN ('me','them','none')),
 check_at REAL,
 people_json TEXT NOT NULL DEFAULT '[]',
 status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','fulfilled','dropped','not_applicable')),
 monitoring TEXT NOT NULL DEFAULT 'active' CHECK (monitoring IN ('active','paused','stopped')),
 inactive_reason TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL DEFAULT 1,
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 origin_task_id TEXT,
 CHECK (status!='open' OR monitoring!='active' OR check_at IS NOT NULL)
);
CREATE INDEX open_items_due ON open_items(status,monitoring,check_at);
CREATE TABLE open_item_history (
 item_id TEXT NOT NULL REFERENCES open_items(id),
 revision INTEGER NOT NULL,
 at REAL NOT NULL,
 evidence TEXT NOT NULL,
 snapshot_json TEXT NOT NULL,
 task_id TEXT,
 PRIMARY KEY(item_id,revision)
);
