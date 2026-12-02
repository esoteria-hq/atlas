-- Outside context has an explicit original source, never NULL-file user authority.
ALTER TABLE llm_wiki_lines ADD COLUMN knowledge_save_id TEXT REFERENCES knowledge_saves(id);
CREATE INDEX llm_wiki_lines_saved_evidence ON llm_wiki_lines(knowledge_save_id);
CREATE TABLE knowledge_people (
    person_id TEXT PRIMARY KEY REFERENCES people(id),
    save_id TEXT NOT NULL REFERENCES knowledge_saves(id),
    relevant_at REAL NOT NULL
);

CREATE TABLE knowledge_wiki_sources (
    line_id INTEGER NOT NULL REFERENCES llm_wiki_lines(id) ON DELETE CASCADE,
    save_id TEXT NOT NULL REFERENCES knowledge_saves(id),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    PRIMARY KEY(line_id,save_id)
);
