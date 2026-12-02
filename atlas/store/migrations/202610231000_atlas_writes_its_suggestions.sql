-- Atlas writes its own suggestions (.scratch/atlas-suggestions/spec.md): a write-up's reading
-- also keeps the moments worth finding in its transcript and what to ask next, and every other
-- page's suggestions are kept by the page's key (its kind, title, what it shows and the user's
-- day) until that changes. A write-up read before this keeps NULL in both: never asked for them,
-- which its page tells apart from asked and found none ('[]').
ALTER TABLE write_up_parts ADD COLUMN moments TEXT;
ALTER TABLE write_up_parts ADD COLUMN asks TEXT;

CREATE TABLE page_suggestions (
    key TEXT PRIMARY KEY,
    -- JSON list of {icon, label, ask}; empty when Atlas found nothing worth asking.
    asks TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX page_suggestions_by_age ON page_suggestions (created_at);
