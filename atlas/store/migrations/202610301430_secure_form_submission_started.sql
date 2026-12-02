-- A Secure Form claim survives a lost fill response or engine restart, so Submit never replays it.
ALTER TABLE secure_forms ADD COLUMN submission_started_at REAL;
