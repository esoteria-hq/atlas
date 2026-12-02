-- What the user said to forget keeps two more kinds of mark (atlas/store/rolodex_forgotten.py):
-- a deal page's names (`deal`) and a topic page's (`topic_page`, since `topic` is already the
-- "don't relearn" marker's; docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md). SQLite
-- can't change a CHECK in place, so the table is rebuilt; every row and column is kept.
CREATE TABLE rolodex_forgotten_rebuilt (
    id INTEGER PRIMARY KEY,
    names TEXT NOT NULL DEFAULT '[]',
    handles TEXT NOT NULL DEFAULT '[]',
    forgotten_at REAL NOT NULL,
    kind TEXT NOT NULL DEFAULT 'person'
        CHECK (kind IN ('person', 'company', 'group', 'deal', 'topic_page', 'words', 'topic'))
);

INSERT INTO rolodex_forgotten_rebuilt (id, names, handles, forgotten_at, kind)
SELECT id, names, handles, forgotten_at, kind FROM rolodex_forgotten;

DROP TABLE rolodex_forgotten;

ALTER TABLE rolodex_forgotten_rebuilt RENAME TO rolodex_forgotten;
