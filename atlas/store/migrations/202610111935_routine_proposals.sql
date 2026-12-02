-- Configuration proposals never enable work until authenticated confirmation.
ALTER TABLE routines ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
ALTER TABLE routines ADD COLUMN requirements_json TEXT NOT NULL DEFAULT '{}';
CREATE TABLE routine_proposals (
 id TEXT PRIMARY KEY,
 session_id TEXT,
 definition TEXT NOT NULL,
 expected_revision INTEGER,
 next_at REAL NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('pending','accepted','cancelled','superseded')),
 routine_id TEXT,
 created_at REAL NOT NULL,
 checks_json TEXT NOT NULL DEFAULT '[]'
);
