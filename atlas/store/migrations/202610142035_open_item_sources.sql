-- Exact source references accompany the private outcome and its dated revision history.
ALTER TABLE open_items ADD COLUMN sources_json TEXT NOT NULL DEFAULT '[]';
