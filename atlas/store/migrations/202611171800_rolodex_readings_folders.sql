-- The Files folders a reading was handed to read whole (JSON list; NULL for one handed none), so a
-- folder that opens after the Mac's documents were read back is read once (atlas/api/rolodex_reading.py).
ALTER TABLE rolodex_readings ADD COLUMN folders TEXT;
