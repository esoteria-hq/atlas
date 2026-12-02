-- A provisional copy found before tidy recognizes a move keeps its exact latest evidence for
-- restoration. Those lines are hidden while consolidated, not confused with earlier versions.
CREATE TABLE llm_wiki_consolidated_lines (
    file_id TEXT NOT NULL REFERENCES llm_wiki_files (id) ON DELETE CASCADE,
    line_id INTEGER NOT NULL REFERENCES llm_wiki_lines (id) ON DELETE CASCADE,
    PRIMARY KEY (file_id, line_id)
);
