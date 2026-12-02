-- A listing denied part of its scope has not completed traversal of that scope.
ALTER TABLE llm_wiki_reading ADD COLUMN incomplete_folders TEXT NOT NULL DEFAULT '[]';
ALTER TABLE llm_wiki_reading ADD COLUMN scope_retry_at REAL;
ALTER TABLE llm_wiki_reading ADD COLUMN scope_attempts INTEGER NOT NULL DEFAULT 0;
