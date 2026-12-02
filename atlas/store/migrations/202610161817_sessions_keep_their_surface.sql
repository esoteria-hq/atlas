-- The surface section a session's prompt is built with when it isn't its trigger's own: a card's
-- discussion runs as a job but is the user's own conversation, so it reads Chat. NULL: the
-- trigger's (`prompt.SURFACE_OF`).
ALTER TABLE sessions ADD COLUMN surface TEXT;
