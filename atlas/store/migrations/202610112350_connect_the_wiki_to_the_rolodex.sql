CREATE TABLE llm_wiki_matches (
    page_id TEXT NOT NULL REFERENCES llm_wiki_pages(id),
    person_id TEXT NOT NULL REFERENCES people(id),
    state TEXT NOT NULL CHECK (state IN ('confirmed', 'refused')),
    changed_at REAL NOT NULL,
    PRIMARY KEY (page_id, person_id)
);
CREATE TABLE llm_wiki_reach_aside (
    page_id TEXT PRIMARY KEY REFERENCES llm_wiki_pages(id),
    set_at REAL NOT NULL
);
