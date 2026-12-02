-- A "who" line for a role a document says someone held before and holds no more ("formerly VP
-- Sales at Acme"): it settles documents disagreeing about that role, and never puts them there
-- now (.scratch/llm-wiki/issues/10-documents-that-disagree.md).
ALTER TABLE llm_wiki_lines ADD COLUMN earlier INTEGER NOT NULL DEFAULT 0 CHECK (earlier IN (0, 1));
