-- Why an Observation never became work, or is still waiting and since when, and why admitted
-- work was fenced before anyone saw it (.scratch/proactivity-explained/spec.md): Admins' answers
-- to "why no card", never shown to the user.
ALTER TABLE proactive_observations ADD COLUMN closed_reason TEXT;
ALTER TABLE proactive_observations ADD COLUMN waiting_reason TEXT;
ALTER TABLE proactive_observations ADD COLUMN waiting_since REAL;
CREATE TABLE task_fences (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    why TEXT NOT NULL,
    fenced_at REAL NOT NULL
);
