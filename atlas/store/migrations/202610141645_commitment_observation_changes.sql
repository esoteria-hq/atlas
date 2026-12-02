-- Promises already quoted in mail/meetings retain a distinct proactive revision stream.
CREATE TABLE commitment_changes (
 commitment_id TEXT PRIMARY KEY REFERENCES commitments(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL DEFAULT 1
);
INSERT INTO commitment_changes(commitment_id) SELECT id FROM commitments;
