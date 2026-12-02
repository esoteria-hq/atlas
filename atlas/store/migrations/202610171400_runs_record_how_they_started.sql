-- What each run began from, once, for a whole-run Rerun: the message it answers, the accounts its
-- tools could reach, and the memory files as they were (texts in trace_texts, named in run_texts
-- so a text no run or call names can go).
ALTER TABLE runs ADD COLUMN start TEXT;
CREATE TABLE run_texts (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (run_id, fingerprint)
) WITHOUT ROWID;
CREATE INDEX run_texts_by_text ON run_texts(fingerprint);
