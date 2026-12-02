-- Resolving a page's record walks the pages merged into it (`llm_wiki_matching.FOLDED_PAGES`),
-- once for every page a list shows; without this index SQLite built a temporary one each time.
CREATE INDEX llm_wiki_pages_by_folded_into ON llm_wiki_pages (folded_into)
    WHERE folded_into IS NOT NULL;
