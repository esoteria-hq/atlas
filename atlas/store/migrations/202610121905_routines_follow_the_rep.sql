-- A routine keeps the rep's time zone unless the rep named another place's time: follows_rep
-- routines move their clock (`timezone`) with the rep's.
ALTER TABLE routines ADD COLUMN follows_rep INTEGER NOT NULL DEFAULT 1;
