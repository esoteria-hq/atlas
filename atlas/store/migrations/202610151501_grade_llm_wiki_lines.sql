-- How accurate the LLM wiki is: a sample of lines checked against their document while it was
-- read, each "supported" or not with why; the score is worked out when read, from these grades
-- and what has become of each line since
-- (docs/adr/2026-10-15-the-llm-wiki-grades-a-sample-while-it-reads.md).
CREATE TABLE llm_wiki_checks (
    line_id INTEGER PRIMARY KEY REFERENCES llm_wiki_lines (id),
    supported INTEGER NOT NULL CHECK (supported IN (0, 1)),
    why TEXT NOT NULL DEFAULT '',
    checked_at REAL NOT NULL
);

-- How many files each Device's reading has read with AI, so one in `llm_wiki.check_one_in` is
-- checked.
ALTER TABLE llm_wiki_reading ADD COLUMN read_by_ai INTEGER NOT NULL DEFAULT 0;
