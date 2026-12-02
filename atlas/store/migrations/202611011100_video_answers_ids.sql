-- A watchVideo Subagent asked about several videos keeps its answer with each of them: a row is
-- one Subagent's question about one file, so the second file no longer replaces the first. The
-- table is rebuilt keyed by both, every column and row kept; the release before still writes it
-- as it did (its INSERT OR REPLACE keyed by the Subagent alone).
CREATE TABLE video_answers_by_both (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    file_id TEXT NOT NULL REFERENCES message_files(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT,
    asked_at REAL NOT NULL,
    PRIMARY KEY (task_id, file_id)
);
INSERT INTO video_answers_by_both (task_id, file_id, question, answer, asked_at)
SELECT task_id, file_id, question, answer, asked_at FROM video_answers;
DROP TABLE video_answers;
ALTER TABLE video_answers_by_both RENAME TO video_answers;
CREATE INDEX video_answers_by_file ON video_answers(file_id, asked_at);
