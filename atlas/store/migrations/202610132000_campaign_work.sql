CREATE TABLE campaign_work (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL,
    requirement TEXT NOT NULL CHECK(requirement IN ('qualification','draft')),
    input_key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    task_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,person_id,requirement,input_key)
);
