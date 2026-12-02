-- When something newer of each person's was last kept from mail or calendar caught up (what is
-- new after the read back), so the hourly reading starts only when someone has something new
-- (atlas/api/rolodex_reading.py). The read back leaves it 0: the first fill reads those.
ALTER TABLE rolodex_to_read ADD COLUMN kept_at REAL NOT NULL DEFAULT 0;
