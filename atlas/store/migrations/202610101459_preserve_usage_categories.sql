-- Keep categories while independent historical migrations rebuild the usage CHECK constraint.
-- Row ids survive those rebuilds; the unified migration restores every original category.
CREATE TABLE preserved_usage_categories (usage_id INTEGER PRIMARY KEY, task TEXT NOT NULL, session_id TEXT);
INSERT INTO preserved_usage_categories SELECT id, task, session_id FROM usage
WHERE task IN ('vision', 'request_scope', 'llm_wiki', 'rolodex');
UPDATE usage SET task='run' WHERE id IN (SELECT usage_id FROM preserved_usage_categories);
UPDATE usage SET session_id='' WHERE session_id IS NULL;
