CREATE TABLE compaction_coverage (
    summary_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    PRIMARY KEY (summary_id, message_id)
);
INSERT INTO compaction_coverage (summary_id,message_id)
SELECT s.id,m.id FROM messages s JOIN messages m ON m.session_id=s.session_id
WHERE s.summary=1 AND m.summary=0 AND m.compacted=1 AND m.id<s.id;
