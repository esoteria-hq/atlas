-- An open, active Open item may have no next check: it waits for news, looked at again only when
-- something arrives or a reasoned check comes due (.scratch/proactivity/spec.md, checks). The
-- rebuild keeps every column; only the CHECK that every active item has a check_at goes.
CREATE TABLE open_items_new (
 id TEXT PRIMARY KEY,
 goal_key TEXT NOT NULL,
 text TEXT NOT NULL,
 done_when TEXT NOT NULL,
 next TEXT NOT NULL,
 waiting_on TEXT NOT NULL CHECK (waiting_on IN ('user','them','atlas','none')),
 check_at REAL,
 people_json TEXT NOT NULL DEFAULT '[]',
 status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','fulfilled','dropped','not_applicable')),
 monitoring TEXT NOT NULL DEFAULT 'active' CHECK (monitoring IN ('active','paused','stopped')),
 inactive_reason TEXT NOT NULL DEFAULT '',
 revision INTEGER NOT NULL DEFAULT 1,
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 origin_task_id TEXT,
 sources_json TEXT NOT NULL DEFAULT '[]',
 deadline REAL,
 check_reason TEXT NOT NULL DEFAULT ''
);
INSERT INTO open_items_new
 SELECT id,goal_key,text,done_when,next,waiting_on,check_at,people_json,status,monitoring,
 inactive_reason,revision,created_at,updated_at,origin_task_id,sources_json,deadline,check_reason
 FROM open_items;
DROP TABLE open_items;
ALTER TABLE open_items_new RENAME TO open_items;
CREATE INDEX open_items_due ON open_items(status,monitoring,check_at);
CREATE INDEX open_items_goal ON open_items(goal_key);
CREATE UNIQUE INDEX open_items_open_goal ON open_items(goal_key) WHERE status='open';
