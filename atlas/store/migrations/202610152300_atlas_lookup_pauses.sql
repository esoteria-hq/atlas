-- Atlas's own lookups paused for this Profile (atlas/store/atlas_lookup_pauses.py): the supplier
-- said the key's record allowance is used up (Blitz's 402), so nothing more is asked until
-- `until`, an hour on. A row for the quote whose lookup met the 402, and one for each quote whose
-- lookup the pause refused since, so each quote's receipt says its lookups paused.
CREATE TABLE atlas_lookup_pauses (
    id INTEGER PRIMARY KEY,
    -- The Sales quote's card.
    quote_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    -- Unix seconds, on the engine's clock: when its lookup met the pause, and when the pause ends.
    at REAL NOT NULL,
    until REAL NOT NULL
);

CREATE INDEX atlas_lookup_pauses_by_end ON atlas_lookup_pauses (until);

-- Records used this month are summed from answered lookups by when they were answered.
CREATE INDEX sales_quote_lookups_by_time ON sales_quote_lookups (at);
