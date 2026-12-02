-- Each lookup Atlas made inside an accepted Sales quote (atlas/store/sales_quotes.py): which
-- step of the quote it served, whether it found what it looked for, and the records the
-- supplier counted (what the rep was charged, in atlas_balance_entries). A miss counts nothing.
-- The quote's receipt is read from these: found of quoted per step, misses free.
CREATE TABLE sales_quote_lookups (
    id INTEGER PRIMARY KEY,
    -- The Sales quote's card.
    quote_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    -- The quote's line it served, such as 'work_emails'.
    step TEXT NOT NULL,
    found INTEGER NOT NULL CHECK (found IN (0, 1)),
    records INTEGER NOT NULL CHECK (records >= 0),
    -- Unix seconds, on the engine's clock.
    at REAL NOT NULL
);

CREATE INDEX sales_quote_lookups_by_quote ON sales_quote_lookups (quote_id, step);
