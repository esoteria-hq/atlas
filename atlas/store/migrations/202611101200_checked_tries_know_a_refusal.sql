-- Whether a checked send's latest try ended with the provider refusing it outright (a 4xx, a rate
-- limit Atlas waited out): the provider took nothing, so a Try again waits only until a send cut
-- off in flight could land (`checked_sends.LANDS_WITHIN`), not an email provider's lag too.
ALTER TABLE checked_tries ADD COLUMN refused INTEGER NOT NULL DEFAULT 0 CHECK (refused IN (0, 1));
