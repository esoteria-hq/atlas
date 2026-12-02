-- A send Atlas's own work made again within a day of one it already made, not sent, its card
-- forgotten unseen (`approvals/send_repeats.py`): kept on the send it repeated, once per run that
-- made it again (a replayed step adds nothing), so What Atlas did says that send wasn't sent again.
CREATE TABLE sends_not_made_again (
 card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
 task_id TEXT,
 at REAL NOT NULL,
 UNIQUE(card_id, task_id)
);
