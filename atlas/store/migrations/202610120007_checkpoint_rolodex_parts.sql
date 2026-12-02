CREATE TABLE rolodex_source_parts (
    part_key TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    created_at REAL NOT NULL
);
