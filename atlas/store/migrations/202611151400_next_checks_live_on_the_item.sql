-- An Open item's Next check is its one timer: a due one starts a Wake-up on the item, no hidden
-- check routine (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md). What the item's
-- check routine carried moves onto the item: whose work it finishes (`check_origin`, the task it
-- continues and that request's words), the limits that work carried and the end date of the goal
-- it serves. Columns only, so the release before still runs on this database.
ALTER TABLE open_items ADD COLUMN check_origin TEXT;
ALTER TABLE open_items ADD COLUMN check_continues_task_id TEXT;
ALTER TABLE open_items ADD COLUMN check_request TEXT;
ALTER TABLE open_items ADD COLUMN check_limits_json TEXT;
ALTER TABLE open_items ADD COLUMN check_ends_at REAL;

UPDATE open_items
SET check_origin = (
        SELECT CASE WHEN r.origin IN ('task_continuation', 'atlas_initiated') THEN r.origin END
        FROM open_item_checks c JOIN routines r ON r.id = c.routine_id
        WHERE c.item_id = open_items.id
    ),
    check_continues_task_id = (
        SELECT r.continues_task_id FROM open_item_checks c JOIN routines r ON r.id = c.routine_id
        WHERE c.item_id = open_items.id
    ),
    check_request = (
        SELECT o.request FROM open_item_checks c JOIN routine_origins o ON o.routine_id = c.routine_id
        WHERE c.item_id = open_items.id ORDER BY o.created_at, o.creator_task_id LIMIT 1
    ),
    check_limits_json = (
        SELECT json_extract(a.scope_json, '$.authority_limits')
        FROM open_item_checks c JOIN routine_automation a ON a.routine_id = c.routine_id
        WHERE c.item_id = open_items.id
    ),
    check_ends_at = (
        SELECT r.ends_at FROM open_item_checks c JOIN routines r ON r.id = c.routine_id
        WHERE c.item_id = open_items.id
    )
WHERE id IN (SELECT item_id FROM open_item_checks);

-- Every check routine is switched off: the item's Next check runs it from now on. The table and
-- the routines stay for the release before, and go in a later release.
UPDATE routines SET enabled = 0, next_at = NULL
WHERE id IN (SELECT routine_id FROM open_item_checks) AND (enabled = 1 OR next_at IS NOT NULL);
