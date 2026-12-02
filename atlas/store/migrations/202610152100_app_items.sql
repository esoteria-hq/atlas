-- The app item each observation is about (its app, title, state, people and link), built when it
-- arrives, while its whole context is there; an Atlas card's about line reads it. It goes with its
-- observation, so a pruned observation leaves no title or names behind.
CREATE TABLE app_items (
    observation_id TEXT PRIMARY KEY REFERENCES proactive_observations(id) ON DELETE CASCADE,
    app TEXT NOT NULL,
    title TEXT NOT NULL,
    state TEXT,
    people_json TEXT NOT NULL DEFAULT '[]',
    link TEXT
);
