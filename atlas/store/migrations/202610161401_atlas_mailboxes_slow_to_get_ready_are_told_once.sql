-- Atlas mailboxes still getting ready a day after their order are told of once, in the chat that
-- bought them, with a notification (atlas/approvals/mailbox_readiness.py): when Atlas said so.
ALTER TABLE atlas_mailbox_orders ADD COLUMN told_not_ready_at REAL;
