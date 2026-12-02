-- The user pressed Stop on the coding job's card (`stopped_on_its_card`): an end it brings as
-- stopped is the user's own act, which the card already shows, so it is kept as told and wakes no
-- run, as Grok Bot's card Stop goes straight to the coordinator. A follow-up clears it.
ALTER TABLE coding_jobs ADD COLUMN stopped_on_card INTEGER NOT NULL DEFAULT 0;
