-- Checkpoint each covered thread and CRM note while an incremental batch is unfinished.
CREATE TABLE ai_read_parts (
    person_id TEXT NOT NULL REFERENCES people(id),
    kind TEXT NOT NULL CHECK (kind IN ('thread', 'crm_text')),
    source_key TEXT NOT NULL,
    read_to REAL NOT NULL,
    PRIMARY KEY (person_id, kind, source_key)
);
