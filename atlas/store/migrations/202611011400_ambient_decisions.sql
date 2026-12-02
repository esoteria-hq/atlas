-- What the Decision model decided about each ambient app change before it could wake Atlas
-- (.scratch/proactivity/spec.md): every question's probability of yes, the open item it picked,
-- whether the change woke Atlas, and the model; never the change's words. Kept 90 days.
CREATE TABLE ambient_decisions (
    observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
    decided_at REAL NOT NULL,
    woke INTEGER NOT NULL CHECK(woke IN (0,1)),
    scores_json TEXT,
    item_id TEXT,
    model TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ambient_decisions_at ON ambient_decisions(decided_at);
