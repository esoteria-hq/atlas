-- Communication and its attention are separate from the pending outcome document.
CREATE TABLE execution_attention (
 task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
 until_at REAL,
 declined INTEGER NOT NULL DEFAULT 0,
 intent TEXT NOT NULL DEFAULT 'result',
 optional_opportunity INTEGER NOT NULL DEFAULT 0,
 opportunity_key TEXT NOT NULL DEFAULT '',
 evidence_signature TEXT NOT NULL DEFAULT ''
);
CREATE TABLE opportunity_declines (
 opportunity_key TEXT PRIMARY KEY,
 evidence_signature TEXT NOT NULL,
 declined_at REAL NOT NULL
);
