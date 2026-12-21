-- Add optional reviewer effort override (low, medium, high, xhigh, max) to Atlas Code sessions.
ALTER TABLE code_sessions ADD COLUMN advisor_effort TEXT;
