-- Add optional mid-session effort override (low, medium, high) to Atlas Code sessions.
ALTER TABLE code_sessions ADD COLUMN effort_override TEXT;
