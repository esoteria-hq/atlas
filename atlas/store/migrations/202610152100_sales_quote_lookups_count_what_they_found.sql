-- A lookup inside a Sales quote counts how many it found (atlas/store/sales_quotes.py): an email
-- or phone lookup finds one or none, a company or people search each result it returned, and a
-- search finding nothing counts none and costs nothing.
CREATE TABLE sales_quote_lookups_counted (
    id INTEGER PRIMARY KEY,
    -- The Sales quote's card.
    quote_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    -- The quote's line it served, such as 'companies' or 'work_emails'.
    step TEXT NOT NULL,
    found INTEGER NOT NULL CHECK (found >= 0),
    records INTEGER NOT NULL CHECK (records >= 0),
    -- Unix seconds, on the engine's clock.
    at REAL NOT NULL
);
INSERT INTO sales_quote_lookups_counted (id, quote_id, step, found, records, at)
SELECT id, quote_id, step, found, records, at FROM sales_quote_lookups;
DROP TABLE sales_quote_lookups;
ALTER TABLE sales_quote_lookups_counted RENAME TO sales_quote_lookups;
CREATE INDEX sales_quote_lookups_by_quote ON sales_quote_lookups (quote_id, step);
