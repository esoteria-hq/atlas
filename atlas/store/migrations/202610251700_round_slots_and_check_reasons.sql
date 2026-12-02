-- Each Round slot that didn't run, and why (GLOSSARY: Round slot): skipped while the slot was
-- current (proactivity off, the last Round still at work, waiting for the morning brief, the queue
-- full) or missed while Atlas wasn't running; a slot that ran is its `rounds` row. And for each
-- Open item check, why it couldn't start and since when, and the work that set it going
-- (a Round's task, when one did) (.scratch/proactivity-explained/spec.md, Round slots and checks).
CREATE TABLE round_slots (
    occurrence TEXT PRIMARY KEY,
    slot_at REAL NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('skipped', 'missed')),
    reason TEXT NOT NULL,
    recorded_at REAL NOT NULL
);
CREATE INDEX round_slots_by_slot ON round_slots(slot_at);
ALTER TABLE open_item_checks ADD COLUMN set_by_task TEXT;
ALTER TABLE open_item_checks ADD COLUMN waiting_reason TEXT;
ALTER TABLE open_item_checks ADD COLUMN waiting_since REAL;
