-- A Rolodex page (people/<slug>.md, companies/<slug>.md) keeps an ask box too, by its path
-- (.scratch/rolodex-wiki/spec.md, The app: Fix tells Atlas on the page).
CREATE TABLE page_asks_new (
    kind TEXT NOT NULL CHECK (kind IN ('person', 'document', 'rolodex')),
    page_id TEXT NOT NULL,
    session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
    PRIMARY KEY (kind, page_id)
);
INSERT INTO page_asks_new (kind, page_id, session_id)
    SELECT kind, page_id, session_id FROM page_asks;
DROP TABLE page_asks;
ALTER TABLE page_asks_new RENAME TO page_asks;
