-- A coding job's token minted before tokens lapsed ends LIFETIME (15 minutes) after it was.
UPDATE coding_job_tokens SET expires_at = created_at + 900 WHERE expires_at IS NULL;
