-- Words that don't collide with the glossary's: a name as matching compares it is its key ("folded"
-- is kept for a page merged into another), and the log names the reading a change happened in (a
-- Run is one execution of the agent harness).
ALTER TABLE llm_wiki_names RENAME COLUMN folded TO name_key;
DROP INDEX llm_wiki_names_by_folded;
CREATE INDEX llm_wiki_names_by_key ON llm_wiki_names (name_key);
ALTER TABLE llm_wiki_log RENAME COLUMN run_id TO reading_id;
