-- A rotated secret's signed test may reuse an earlier generation's delivery id.
CREATE TABLE custom_webhook_receipts_new (
 route TEXT NOT NULL,
 delivery_id TEXT NOT NULL,
 generation INTEGER NOT NULL,
 received_at REAL NOT NULL,
 PRIMARY KEY(route,generation,delivery_id)
);
INSERT INTO custom_webhook_receipts_new
 SELECT route,delivery_id,generation,received_at FROM custom_webhook_receipts;
DROP TABLE custom_webhook_receipts;
ALTER TABLE custom_webhook_receipts_new RENAME TO custom_webhook_receipts;
