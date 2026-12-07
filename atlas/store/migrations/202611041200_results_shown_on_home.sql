-- When Home first showed a requested action as a Result: its money research starts only then. NULL
-- until it shows.
ALTER TABLE requested_actions ADD COLUMN shown_at REAL;
