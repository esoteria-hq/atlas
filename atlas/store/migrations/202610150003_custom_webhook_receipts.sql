-- Valid signed tests establish current generation coverage without starting disabled work.
CREATE TABLE custom_webhook_receipts (
 route TEXT NOT NULL,
 delivery_id TEXT NOT NULL,
 generation INTEGER NOT NULL,
 received_at REAL NOT NULL,
 PRIMARY KEY(route,delivery_id)
);
