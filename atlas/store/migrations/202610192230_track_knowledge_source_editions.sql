-- Content may return to an earlier value after a real intervening revision.
ALTER TABLE knowledge_sources ADD COLUMN edition INTEGER NOT NULL DEFAULT 0;
CREATE TABLE knowledge_source_heads (
    source_key TEXT PRIMARY KEY,
    revision TEXT NOT NULL,
    edition INTEGER NOT NULL
);
ALTER TABLE facts ADD COLUMN knowledge_save_id TEXT REFERENCES knowledge_saves(id);
ALTER TABLE facts ADD COLUMN source_active INTEGER NOT NULL DEFAULT 1;
CREATE INDEX knowledge_facts_by_save ON facts(knowledge_save_id) WHERE knowledge_save_id IS NOT NULL;
