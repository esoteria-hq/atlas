-- Document source boundaries survive changes to the bounded reading partition.
ALTER TABLE llm_wiki_progress ADD COLUMN next_page INTEGER;
ALTER TABLE llm_wiki_progress ADD COLUMN next_offset INTEGER NOT NULL DEFAULT 0;
