-- An Open item names whose job it is: the user, someone else (them), Atlas, or nobody (none).
-- "me" meant the user, but Atlas read it as itself (.scratch/open-item-owner/spec.md).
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
 CHECK (status!='open' OR monitoring!='active' OR check_at IS NOT NULL)
);
INSERT INTO open_items_new
 SELECT id,goal_key,text,done_when,next,
 CASE waiting_on WHEN 'me' THEN 'user' ELSE waiting_on END,
 check_at,people_json,status,monitoring,
 inactive_reason,revision,created_at,updated_at,origin_task_id,sources_json FROM open_items;
DROP TABLE open_items;
ALTER TABLE open_items_new RENAME TO open_items;
CREATE INDEX open_items_due ON open_items(status,monitoring,check_at);
CREATE INDEX open_items_goal ON open_items(goal_key);
CREATE UNIQUE INDEX open_items_open_goal ON open_items(goal_key) WHERE status='open';
UPDATE open_item_history SET snapshot_json=json_set(snapshot_json,'$.waiting_on','user')
 WHERE json_extract(snapshot_json,'$.waiting_on')='me';
-- A check reads the instruction saved with its routine, rewritten only when its item changes, so
-- checks saved before owners were named get the new words here (`api/open_item_scope.py`).
UPDATE routines SET instruction=replace(instruction,
 'If it''s still going on, do what you can now and keep or move the next check.',
 'If it''s still going on, act on whose job it is (waiting_on), then keep or move the next check. them: look for what they owe; when it''s late, tell the user and prepare the nudge as its card. user: when your tools can make the thing they promised (the reply, the document, the invite), prepare it as its card; otherwise look for signs they did it and remind them when it''s due unless you already have, but never do it yourself, plan it for them or ask for access to do it. atlas: do it. none: check whether the wait is over.')
 WHERE id IN (SELECT routine_id FROM open_item_checks);
