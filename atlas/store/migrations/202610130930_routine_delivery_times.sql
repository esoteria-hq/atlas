-- Research may finish before the rep's requested card and notification time.
ALTER TABLE routines ADD COLUMN deliver_at REAL;
ALTER TABLE execution_cards ADD COLUMN deliver_at REAL;
