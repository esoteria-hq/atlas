-- A row's research answer is to a question the rep set: the question is kept beside it, so a
-- later research with another question covers the row again.

ALTER TABLE prospect_rows ADD COLUMN research_question TEXT;
