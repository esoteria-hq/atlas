-- A coding job's model relay token lives minutes, renewed while its job is seen working
-- (atlas/store/coding_job_tokens.py): when it lapses unless renewed first. A token minted before
-- this column lapses `coding_job_tokens.LIFETIME` after it was made.
ALTER TABLE coding_job_tokens ADD COLUMN expires_at REAL;
