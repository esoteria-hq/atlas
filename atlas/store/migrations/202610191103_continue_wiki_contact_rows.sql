-- Contact-list checkpoints contain only the supported matched cells, never whole rows.
CREATE TABLE llm_wiki_contacts (
    file_id TEXT PRIMARY KEY REFERENCES llm_wiki_files(id),
    fingerprint TEXT NOT NULL,
    extraction_version TEXT NOT NULL,
    sheet INTEGER NOT NULL,
    row_number INTEGER NOT NULL,
    total INTEGER NOT NULL,
    considered INTEGER NOT NULL,
    retained INTEGER NOT NULL,
    skipped INTEGER NOT NULL,
    ignored_columns TEXT NOT NULL,
    unrecognized_sheets TEXT NOT NULL,
    complete INTEGER NOT NULL DEFAULT 0 CHECK (complete IN (0, 1))
);
CREATE TABLE llm_wiki_contact_parts (
    file_id TEXT NOT NULL REFERENCES llm_wiki_contacts(file_id) ON DELETE CASCADE,
    considered INTEGER NOT NULL,
    people TEXT NOT NULL,
    PRIMARY KEY (file_id, considered)
);
