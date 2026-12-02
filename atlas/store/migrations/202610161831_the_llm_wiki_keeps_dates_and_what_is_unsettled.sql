-- A document speaks as of its date (.scratch/instructions-rewrite/design/part2/group_9.json, 9.4):
-- each line keeps the date or period the document gives for it, as the document writes it
-- (`as_of`: "since 2021", "as of March 2021"; NULL when it gives none), beside the file's own date
-- (`document_date`). What a document contradicts or leaves open (two titles for one person, a
-- link it hedges) is kept per file with a quote for each side (`quotes`, a JSON array), on the
-- page it is about when the document names one (`page_id`); a newer version of the file replaces
-- them.

ALTER TABLE llm_wiki_lines ADD COLUMN as_of TEXT;

CREATE TABLE llm_wiki_unclear (
    id INTEGER PRIMARY KEY,
    file_id TEXT NOT NULL REFERENCES llm_wiki_files (id),
    page_id TEXT REFERENCES llm_wiki_pages (id),
    about TEXT NOT NULL,
    text TEXT NOT NULL,
    quotes TEXT NOT NULL,
    written_at REAL NOT NULL
);

CREATE INDEX llm_wiki_unclear_by_file ON llm_wiki_unclear (file_id);
CREATE INDEX llm_wiki_unclear_by_page ON llm_wiki_unclear (page_id) WHERE page_id IS NOT NULL;
