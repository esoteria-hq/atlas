-- A card's Worth reads the brief its work is for by the work's task, once for every card Home lists
-- (`card_worth`): without an index each read went through every brief, most of a busy year's
-- 200-card list.
CREATE INDEX briefs_by_task ON briefs(task_id);
