-- Google transport acknowledgement is independent of mail and Rolodex read positions.
CREATE TABLE google_callback_receipts (
 route TEXT NOT NULL,
 delivery_id TEXT NOT NULL,
 received_at REAL NOT NULL,
 PRIMARY KEY(route, delivery_id)
);
