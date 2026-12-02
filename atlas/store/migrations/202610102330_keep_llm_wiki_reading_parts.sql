-- Paid LLM wiki reading steps survive a pause or restart, tied to exactly one file version.
-- Only the kind and quote-checked findings are kept; no document text or staged file.
CREATE TABLE llm_wiki_progress (
    file_id TEXT PRIMARY KEY REFERENCES llm_wiki_files (id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    kind TEXT NOT NULL,
    answers TEXT NOT NULL DEFAULT '[]',
    unquoted INTEGER NOT NULL DEFAULT 0
);
