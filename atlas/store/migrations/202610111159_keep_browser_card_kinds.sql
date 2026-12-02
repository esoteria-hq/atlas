-- Preserve legacy website receipts across the immutable CRM card rebuild.
CREATE TABLE preserved_browser_kinds AS
SELECT id, kind, connection_id, picture FROM approvals
WHERE kind='browser.send' OR picture IS NOT NULL OR connection_id IS NULL;
UPDATE approvals SET kind='email.send' WHERE kind='browser.send';
UPDATE approvals SET connection_id='' WHERE connection_id IS NULL;
