-- Persist pluggable coding harness selection and external CLI session handle on Atlas Code sessions.
ALTER TABLE code_sessions ADD COLUMN harness TEXT NOT NULL DEFAULT 'atlas';
ALTER TABLE code_sessions ADD COLUMN external_session_id TEXT;
