-- A notice Atlas raised without the user in the turn (a card of its own work, a routine's or a
-- check's, a card it posted by itself in a chat) waits for the hours the user lets Atlas write
-- first (docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md). Of those made
-- before: a posted card's, and a card's whose notice came from the card's own session, unless the
-- user asked for the card (a notice from another session is the user's ask in its discussion).
ALTER TABLE task_notifications ADD COLUMN writes_first INTEGER NOT NULL DEFAULT 0;
UPDATE task_notifications SET writes_first = 1
WHERE card_id IS NOT NULL OR EXISTS (
  SELECT 1 FROM execution_cards c JOIN tasks t ON t.id = c.task_id
  WHERE c.task_id = task_notifications.task_id AND c.origin_kind <> 'rep'
    AND t.session_id = task_notifications.session_id
);
