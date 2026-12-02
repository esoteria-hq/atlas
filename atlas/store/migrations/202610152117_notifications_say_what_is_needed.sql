-- A notification says what its card needs (approval, question or stuck) and the card's heading.
-- Notices of the old kinds (a finished run, a failure, a generic wait) are not shown again: the
-- cards that still need the rep are on Approvals.
UPDATE task_notifications SET delivered = 1 WHERE kind NOT IN ('approval', 'question', 'stuck');
ALTER TABLE task_notifications RENAME COLUMN message TO heading;
