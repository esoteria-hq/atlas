-- The name of the meeting a brief or write-up is about, as its title gave it when written or after
-- the user renamed its recording; NULL for a morning brief and one written without a meeting.
-- `title` is still written, as Atlas 0.1.10 reads it.
ALTER TABLE briefs ADD COLUMN meeting_title TEXT;
