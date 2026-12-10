-- Cached skill description embeddings per embedding model, keyed by `(model_id, skill_name)`
-- alongside the SHA-256 `content_hash` of the embedded text, so switching embedding models or
-- editing a skill only re-embeds what changed (atlas/store/skill_embeddings.py).
CREATE TABLE IF NOT EXISTS skill_embeddings (
    model_id TEXT NOT NULL,
    skill_name TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, skill_name)
);
