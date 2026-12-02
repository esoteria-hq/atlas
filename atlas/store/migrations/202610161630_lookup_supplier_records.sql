-- Supplier usage stays separate from customer charges: unknown attempts retain their maximum
-- against the Profile's share, even though the rep never pays for their missing answers.
ALTER TABLE sales_quote_lookups ADD COLUMN supplier_records INTEGER NOT NULL DEFAULT 0
    CHECK (supplier_records >= 0);
UPDATE sales_quote_lookups SET supplier_records = CASE
    WHEN outcome = 'answered' THEN records
    WHEN outcome = 'uncharged' THEN asked
    ELSE 0
END;
