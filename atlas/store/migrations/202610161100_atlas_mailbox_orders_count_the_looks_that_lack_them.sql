-- An Atlas mailbox order whose answer was lost is proven absent before it is ever asked again
-- (atlas/store/atlas_mailboxes.py): how many looks in a row among the supplier's orders lacked it.
ALTER TABLE atlas_mailbox_orders ADD COLUMN absent_looks INTEGER NOT NULL DEFAULT 0
    CHECK (absent_looks >= 0);
