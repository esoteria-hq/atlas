-- A CRM link outlives its connection: removing a CRM connection keeps everything read from it
-- (the Rolodex deletes no one, and facts, proofs and held meetings name their links), so the link
-- stays with no connection instead of going with it. Rebuilt, as SQLite can't change a column's
-- constraint in place; every link keeps its id, and the index and change-counting triggers are
-- made again. Migrations run with foreign keys off, so the rows that name a link stay as they are.

CREATE TABLE crm_links_rebuilt (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('person', 'company', 'deal', 'touch')),
    subject_id TEXT NOT NULL,
    -- The CRM connection it was read in; NULL once that connection is removed.
    connection_id TEXT REFERENCES connections (id) ON DELETE SET NULL,
    -- The CRM's word for the record's object ("contact", "deal") and its id there.
    crm_object TEXT NOT NULL,
    crm_id TEXT NOT NULL,
    -- Whether the rep owns it in the CRM; Atlas never changes a teammate's record.
    rep_owns INTEGER NOT NULL DEFAULT 0 CHECK (rep_owns IN (0, 1)),
    crm_changed_at REAL,
    read_at REAL NOT NULL,
    UNIQUE (connection_id, crm_object, crm_id)
);

INSERT INTO crm_links_rebuilt
    (id, subject, subject_id, connection_id, crm_object, crm_id, rep_owns, crm_changed_at,
     read_at)
SELECT id, subject, subject_id, connection_id, crm_object, crm_id, rep_owns, crm_changed_at,
    read_at
FROM crm_links;

DROP TABLE crm_links;

ALTER TABLE crm_links_rebuilt RENAME TO crm_links;

CREATE INDEX crm_links_by_subject ON crm_links (subject, subject_id);

CREATE TRIGGER crm_links_counted_on_insert AFTER INSERT ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_links_counted_on_update AFTER UPDATE ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER crm_links_counted_on_delete AFTER DELETE ON crm_links BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;
