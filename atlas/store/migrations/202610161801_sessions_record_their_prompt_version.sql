-- The version of Atlas's main instructions a session's frozen prompt was built from. NULL for a
-- prompt built before versions were recorded with the session, which its next run builds again.
ALTER TABLE sessions ADD COLUMN prompt_version TEXT;
