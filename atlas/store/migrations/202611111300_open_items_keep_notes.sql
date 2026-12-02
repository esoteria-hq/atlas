-- Each Open item keeps notes: a short current summary Atlas rewrites, so reading the item alone is
-- enough to carry on (docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md). An item
-- whose heading grew into a progress log keeps every word in its notes, its heading cut to the
-- 120 characters a heading now holds. Only a heading longer than that changes, so a second run
-- finds nothing to do.
ALTER TABLE open_items ADD COLUMN notes TEXT NOT NULL DEFAULT '';
UPDATE open_items
SET notes = CASE WHEN notes = '' THEN text ELSE notes || char(10) || char(10) || text END,
    text = rtrim(substr(text, 1, 119)) || '…'
WHERE length(text) > 120;
