-- Keep a first CRM read's page cursor across worker leases and restarts.
ALTER TABLE read_positions ADD COLUMN cursor TEXT;
