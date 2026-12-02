-- Failure recovery is independent of source modification dates.
ALTER TABLE llm_wiki_files ADD COLUMN failure_kind TEXT CHECK (failure_kind IN ('retryable', 'unsupported'));
ALTER TABLE llm_wiki_files ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE llm_wiki_files ADD COLUMN retry_at REAL;
UPDATE llm_wiki_files SET failure_kind = 'retryable', retry_at = 0 WHERE state = 'failed';
CREATE INDEX llm_wiki_files_by_retry ON llm_wiki_files (device_id, retry_at) WHERE state = 'failed';
