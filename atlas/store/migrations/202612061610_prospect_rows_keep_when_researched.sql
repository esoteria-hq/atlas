-- When each row's research answer was written (Unix seconds), so the list view says its age; NULL
-- for an answer written before this column.
ALTER TABLE prospect_rows ADD COLUMN research_at REAL;
