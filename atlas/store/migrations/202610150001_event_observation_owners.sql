-- Accepted workflow identities are frozen with each observation, before queue admission.
CREATE TABLE observation_owners (
 observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
 owners_json TEXT NOT NULL,
 decision_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL
);
