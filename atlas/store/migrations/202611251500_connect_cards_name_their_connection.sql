-- A Connect card asking to reconnect a lost custom connection names that connection: two custom
-- connections can share a server's address, so the address alone can't say which one it waits for.
ALTER TABLE connect_cards ADD COLUMN connection_id TEXT REFERENCES connections(id) ON DELETE SET NULL;
