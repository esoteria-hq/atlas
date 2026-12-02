-- A connection Atlas supplies itself rather than one the rep made (atlas/store/connections.py):
-- the Profile's Atlas-supplied Instantly workspace in Esoteria's account, which the operator sets
-- (`atlas instantly-workspace set`). It is never listed as one of the rep's connections, never
-- reached by their tools and never theirs to disconnect; its key is kept as any connection's.
ALTER TABLE connections ADD COLUMN atlas_supplied INTEGER NOT NULL DEFAULT 0
    CHECK (atlas_supplied IN (0, 1));
