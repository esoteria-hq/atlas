-- When Home first showed a requested action as a Result: its money research starts only then
-- (.scratch/home-today-output/issues/03-results-get-their-money-label.md). NULL until it shows.
ALTER TABLE requested_actions ADD COLUMN shown_at REAL;
