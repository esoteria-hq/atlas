-- The coding jobs whose cards show under words a run ended on that the harness sent for it
-- (atlas/store/closing_word_jobs.py): the jobs its turn worked on, in order, so a reopened chat
-- shows the cards the live one did. A table of its own, not a field of the message's chat display
-- metadata, which the previous release reads with no room for a field it doesn't know.
CREATE TABLE closing_word_jobs (
    message_id INTEGER NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    PRIMARY KEY (message_id, position)
);
