-- llm_wiki_search: a full-text index (FTS5) of every LLM wiki page by its name, its other names
-- and the text of its standing lines (current, or from a file that's gone), queried like session
-- search (atlas/store/search.py: every word, as a prefix). One row per page, at the page's rowid;
-- triggers rewrite a page's row whenever any of it changes. Hidden and merged pages are indexed
-- but never returned: which pages show is worked out on read.

CREATE VIEW llm_wiki_search_source AS
    SELECT p.rowid AS page_rowid,
           p.id AS page_id,
           p.name AS name,
           (SELECT group_concat(n.name, ' ') FROM llm_wiki_names n
            WHERE n.page_id = p.id AND n.name != p.name) AS other_names,
           (SELECT group_concat(l.text, ' ') FROM llm_wiki_lines l
            WHERE l.page_id = p.id AND l.status IN ('current', 'file_gone')) AS lines
    FROM llm_wiki_pages p;

CREATE VIRTUAL TABLE llm_wiki_search USING fts5(name, other_names, lines);

CREATE TRIGGER llm_wiki_search_page_added AFTER INSERT ON llm_wiki_pages BEGIN
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id = new.id;
END;

CREATE TRIGGER llm_wiki_search_page_renamed AFTER UPDATE OF name ON llm_wiki_pages BEGIN
    DELETE FROM llm_wiki_search WHERE rowid = new.rowid;
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id = new.id;
END;

CREATE TRIGGER llm_wiki_search_name_added AFTER INSERT ON llm_wiki_names BEGIN
    DELETE FROM llm_wiki_search
    WHERE rowid = (SELECT rowid FROM llm_wiki_pages WHERE id = new.page_id);
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id = new.page_id;
END;

-- A name moved by a merge or its undo: both its pages are rewritten.
CREATE TRIGGER llm_wiki_search_name_moved AFTER UPDATE OF page_id ON llm_wiki_names BEGIN
    DELETE FROM llm_wiki_search
    WHERE rowid IN (SELECT rowid FROM llm_wiki_pages WHERE id IN (old.page_id, new.page_id));
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id IN (old.page_id, new.page_id);
END;

CREATE TRIGGER llm_wiki_search_line_added AFTER INSERT ON llm_wiki_lines BEGIN
    DELETE FROM llm_wiki_search
    WHERE rowid = (SELECT rowid FROM llm_wiki_pages WHERE id = new.page_id);
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id = new.page_id;
END;

-- A line set aside, reworded or moved by a merge or its undo: both its pages are rewritten.
CREATE TRIGGER llm_wiki_search_line_changed
AFTER UPDATE OF status, text, page_id ON llm_wiki_lines BEGIN
    DELETE FROM llm_wiki_search
    WHERE rowid IN (SELECT rowid FROM llm_wiki_pages WHERE id IN (old.page_id, new.page_id));
    INSERT INTO llm_wiki_search (rowid, name, other_names, lines)
    SELECT page_rowid, name, other_names, lines
    FROM llm_wiki_search_source WHERE page_id IN (old.page_id, new.page_id);
END;
