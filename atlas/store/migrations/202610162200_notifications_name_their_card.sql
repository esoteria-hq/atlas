-- A notice of an approval card Atlas posted by itself (a renewal quote) names that card: it is
-- shown while the card waits for the rep's yes, and a click opens it.
ALTER TABLE task_notifications ADD COLUMN card_id TEXT REFERENCES approvals(id) ON DELETE CASCADE;
