-- A folder of Files switched on a Mac asks that Mac's next reading to list its whole window again
-- (a folder back on holds old files a check for what changed won't reach): when it was asked, in
-- Unix seconds; NULL while nothing asks. The first fill and the last check stay as they were.
ALTER TABLE llm_wiki_reading ADD COLUMN list_again_at REAL;
