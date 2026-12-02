-- rolodex_search: a full-text index (FTS5) of everyone in the Rolodex by name, handles (with the
-- names seen with them), company and its web addresses, title, labels and note text, queried
-- like session search (atlas/store/search.py: every word, as a prefix). One row per person, at
-- the person's rowid; triggers rewrite a person's row whenever any of it changes. Robots and the
-- rep's own addresses are indexed but never returned: who they are is worked out on read.

CREATE VIEW rolodex_search_source AS
    SELECT p.rowid AS person_rowid,
           trim(coalesce(p.first_name, '') || ' ' || coalesce(p.last_name, '')) AS name,
           (SELECT group_concat(h.value || ' ' || h.names_seen, ' ')
            FROM handles h WHERE h.person_id = p.id) AS handles,
           (SELECT c.name || ' ' || coalesce(
                (SELECT group_concat(d.domain, ' ') FROM company_domains d
                 WHERE d.company_id = c.id), '')
            FROM companies c WHERE c.id = p.company_id) AS company,
           p.title AS title,
           (SELECT group_concat(l.label, ' ') FROM labels l WHERE l.person_id = p.id) AS labels,
           (SELECT group_concat(t.text, ' ')
            FROM touch_people tp JOIN touches t ON t.id = tp.touch_id
            WHERE tp.person_id = p.id AND t.kind = 'note' AND t.text IS NOT NULL) AS notes,
           p.id AS person_id,
           p.company_id AS company_id
    FROM people p;

CREATE VIRTUAL TABLE rolodex_search USING fts5(name, handles, company, title, labels, notes);

CREATE TRIGGER rolodex_search_person_added AFTER INSERT ON people BEGIN
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = new.id;
END;

CREATE TRIGGER rolodex_search_person_changed
AFTER UPDATE OF first_name, last_name, title, company_id ON people BEGIN
    DELETE FROM rolodex_search WHERE rowid = new.rowid;
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = new.id;
END;

CREATE TRIGGER rolodex_search_handle_added AFTER INSERT ON handles BEGIN
    DELETE FROM rolodex_search WHERE rowid = (SELECT rowid FROM people WHERE id = new.person_id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = new.person_id;
END;

-- A handle moved by a merge or undo, or a name seen with it: both its people are rewritten.
CREATE TRIGGER rolodex_search_handle_changed
AFTER UPDATE OF person_id, value, names_seen ON handles BEGIN
    DELETE FROM rolodex_search
    WHERE rowid IN (SELECT rowid FROM people WHERE id IN (old.person_id, new.person_id));
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id IN (old.person_id, new.person_id);
END;

CREATE TRIGGER rolodex_search_company_changed AFTER UPDATE OF name ON companies BEGIN
    DELETE FROM rolodex_search
    WHERE rowid IN (SELECT rowid FROM people WHERE company_id = new.id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE company_id = new.id;
END;

CREATE TRIGGER rolodex_search_domain_added AFTER INSERT ON company_domains BEGIN
    DELETE FROM rolodex_search
    WHERE rowid IN (SELECT rowid FROM people WHERE company_id = new.company_id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE company_id = new.company_id;
END;

CREATE TRIGGER rolodex_search_label_added AFTER INSERT ON labels BEGIN
    DELETE FROM rolodex_search WHERE rowid = (SELECT rowid FROM people WHERE id = new.person_id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = new.person_id;
END;

CREATE TRIGGER rolodex_search_label_removed AFTER DELETE ON labels BEGIN
    DELETE FROM rolodex_search WHERE rowid = (SELECT rowid FROM people WHERE id = old.person_id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = old.person_id;
END;

-- A note reaches the index when its person is put on it.
CREATE TRIGGER rolodex_search_note_added AFTER INSERT ON touch_people
WHEN (SELECT kind FROM touches WHERE id = new.touch_id) = 'note' BEGIN
    DELETE FROM rolodex_search WHERE rowid = (SELECT rowid FROM people WHERE id = new.person_id);
    INSERT INTO rolodex_search (rowid, name, handles, company, title, labels, notes)
    SELECT person_rowid, name, handles, company, title, labels, notes
    FROM rolodex_search_source WHERE person_id = new.person_id;
END;
