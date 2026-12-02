-- An Open item's check reads the instruction saved with its routine, rewritten only when its item
-- changes, so checks saved before OPEN_ITEMS.md get its words here (`api/open_item_scope.py`,
-- .scratch/proactivity/spec.md): read the item's block, close it when it's over, and set a Next
-- check only with a reason.
UPDATE routines SET instruction=replace(replace(replace(replace(instruction,
 'the item (open_items get) for its stage, next step and history.',
 'its block in OPEN_ITEMS.md (open_items read).'),
 'its monitoring is paused or stopped',
 'its tracking is paused or stopped'),
 'resolve the item and end this follow-up.',
 'close the item and end this follow-up.'),
 'If it''s still going on, act on whose job it is (waiting_on), then keep or move the next check.',
 'If it''s still going on, act on whose move it is, then write its Next check: a time with the reason to look then, or none (why) to wait for news.')
 WHERE id IN (SELECT routine_id FROM open_item_checks);
