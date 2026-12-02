-- An observation held for paused workflows names their revisions; any change releases it.
ALTER TABLE proactive_observations ADD COLUMN held_owners TEXT;
