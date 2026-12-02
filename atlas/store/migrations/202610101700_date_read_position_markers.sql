-- When each read position's changed-since marker was taken (Unix seconds), so that when the
-- provider no longer honours it (Gmail keeps its history about a week) the gap is re-read by date
-- from then. A marker taken before this column existed is dated from the start of what its first
-- read covers: re-reading from there misses nothing.

ALTER TABLE read_positions ADD COLUMN marker_at REAL;

UPDATE read_positions SET marker_at = reads_back_to WHERE marker IS NOT NULL;
