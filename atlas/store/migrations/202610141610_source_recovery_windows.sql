-- A paged history recovery keeps its initial marker and time window until the last page.
ALTER TABLE source_positions ADD COLUMN catchup_after REAL;
ALTER TABLE source_positions ADD COLUMN catchup_before REAL;
ALTER TABLE source_positions ADD COLUMN catchup_marker TEXT;
