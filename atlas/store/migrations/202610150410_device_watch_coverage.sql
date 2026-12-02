-- A completed file-change window's end, so the next window starts there rather than at the
-- moment its last page was read.
ALTER TABLE device_source_watches ADD COLUMN covered_until REAL;
