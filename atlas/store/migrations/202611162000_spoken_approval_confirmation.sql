ALTER TABLE approvals ADD COLUMN decided_lit TEXT CHECK (decided_lit IN ('arrival', 'opened', 'drafted'));
ALTER TABLE approvals ADD COLUMN proposed_run_id TEXT REFERENCES runs(id) ON DELETE SET NULL;

CREATE TABLE spoken_approval_counts (
    kind TEXT PRIMARY KEY,
    confirmed INTEGER NOT NULL CHECK (confirmed BETWEEN 0 AND 3)
);

CREATE TABLE spoken_approval_confirms (
    id TEXT PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
    content_revision INTEGER NOT NULL,
    effect TEXT NOT NULL,
    lit TEXT NOT NULL CHECK (lit IN ('arrival', 'opened', 'drafted')),
    expires_at REAL NOT NULL,
    used_at REAL
);
CREATE INDEX spoken_approval_confirms_card ON spoken_approval_confirms(card_id, content_revision);
