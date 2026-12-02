-- Unavailable promise sources retain bounded retries without blocking newer ready evidence.
CREATE TABLE promise_source_retries (
 commitment_id TEXT PRIMARY KEY REFERENCES commitments(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL,
 next_at REAL NOT NULL,
 problem TEXT NOT NULL
);
