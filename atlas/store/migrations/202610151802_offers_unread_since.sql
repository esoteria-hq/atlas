-- Since when an open offer's thread has failed to read, so a thread Atlas can't read for a day
-- becomes a stuck card rather than a silent retry until the offer ends.
ALTER TABLE offers ADD COLUMN unread_since REAL;
