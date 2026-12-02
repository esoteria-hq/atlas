-- The trigger's own instructions given at a session's first run (a job's prompt, for example),
-- which every build of its system prompt puts in the context tier. Chat gives none.
ALTER TABLE sessions ADD COLUMN instructions TEXT;
