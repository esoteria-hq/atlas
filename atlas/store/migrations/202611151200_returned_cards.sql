-- A card whose send its connection turned back, because the connection needed reconnecting,
-- waits for the user again instead of failing (`store/returned_cards.py`): when and through
-- which connection, so the card says it didn't go and asks for a fresh yes.
CREATE TABLE returned_cards (
 card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
 connection_id TEXT NOT NULL,
 returned_at REAL NOT NULL
);
