-- An Auto Review rule can be saved from an email or Slack draft card's menu, for exactly that
-- card's recipients (source `draft_card`). SQLite can't change a CHECK constraint in place, so the
-- table is rebuilt with every row and column kept and every earlier source still allowed.
CREATE TABLE auto_review_rules_rebuilt (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('allow_automatically', 'ask_first')),
    -- Where the user saved it: typed in Settings, Always allow on a card, an "Add rule?" card, or
    -- a draft card's menu.
    source TEXT NOT NULL CHECK (source IN ('settings', 'card', 'chat', 'draft_card')),
    created_at REAL NOT NULL
);

INSERT INTO auto_review_rules_rebuilt (rowid, id, text, kind, source, created_at)
SELECT rowid, id, text, kind, source, created_at FROM auto_review_rules;

DROP TABLE auto_review_rules;
ALTER TABLE auto_review_rules_rebuilt RENAME TO auto_review_rules;
