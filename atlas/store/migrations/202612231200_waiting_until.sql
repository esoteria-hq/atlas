-- When a change that waits is next looked at (`observations.waiting`), for one waiting to be read
-- again; NULL for one looked at on every pass.
ALTER TABLE proactive_observations ADD COLUMN waiting_until REAL;
