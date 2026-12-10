-- Cached embedding vectors for past-chat messages and Rolodex pages, namespaced by `model_id`
-- alongside the SHA-256 `content_hash` of the embedded text, so switching embedding models or
-- editing content only re-embeds what changed (atlas/store/search_embeddings.py).
CREATE TABLE IF NOT EXISTS message_embeddings (
    model_id TEXT NOT NULL,
    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, message_id)
);

CREATE INDEX IF NOT EXISTS message_embeddings_by_message
    ON message_embeddings (message_id);

CREATE TABLE IF NOT EXISTS rolodex_embeddings (
    model_id TEXT NOT NULL,
    page_path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (model_id, page_path)
);
