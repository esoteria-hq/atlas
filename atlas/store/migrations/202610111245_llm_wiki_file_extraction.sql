-- A reader version is independent of file bytes, for outcomes and paid reading parts.
ALTER TABLE llm_wiki_files ADD COLUMN extraction_version TEXT NOT NULL DEFAULT '1';
ALTER TABLE llm_wiki_progress ADD COLUMN extraction_version TEXT NOT NULL DEFAULT '1';
ALTER TABLE llm_wiki_reading ADD COLUMN file_reading_version TEXT NOT NULL DEFAULT '1';
