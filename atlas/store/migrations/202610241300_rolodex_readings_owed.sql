-- The sources a first-fill reading began owed and how far each had got (JSON), so one that got
-- nowhere waits for something to change before the next starts (atlas/api/rolodex_reading.py).
ALTER TABLE rolodex_readings ADD COLUMN owed TEXT;
