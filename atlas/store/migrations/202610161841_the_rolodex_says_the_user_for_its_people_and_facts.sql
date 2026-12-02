-- The Rolodex says "user" where it said "rep" for its people and facts too
-- (.scratch/instructions-rewrite/spec.md, 3): how someone came in (`people.came_in`, added by the
-- user's hand), who says what they are (`people.relationship_by`), who left them out of every
-- draft (`people.left_out_by`) and a fact's rank (`facts.rank`, the user's word). Old values are
-- migrated, never read both ways. SQLite changes a CHECK only by rebuilding, and `people` can't be
-- rebuilt under another name and renamed back: the view `rolodex_search_source` and the search
-- triggers on handles, labels, companies, company domains and touch people name it, and a rename
-- re-checks them while it is missing. So each table's rows are copied aside, the table is made
-- again under its own name with every column and rowid (the search index is keyed by people's
-- rowids), and its indexes and triggers (202610101701) are made again. Migrations run with
-- foreign keys off, so the rows naming them stay.

CREATE TABLE people_kept AS SELECT rowid AS kept_rowid, * FROM people;

DROP TABLE people;

CREATE TABLE people (
    id TEXT PRIMARY KEY,
    first_name TEXT,
    last_name TEXT,
    title TEXT,
    department TEXT,
    company_id TEXT REFERENCES companies (id),
    linkedin TEXT,
    -- A shared inbox is an address several people answer (info@); a robot sends bulk or
    -- automatic mail and is never shown or found.
    kind TEXT NOT NULL DEFAULT 'person' CHECK (kind IN ('person', 'shared_inbox', 'robot')),
    -- What they are to the user; NULL while nobody knows. Set by the user's word, or with proof:
    -- a deal, a touch and its quote, or a CRM link.
    relationship TEXT CHECK (relationship IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    relationship_by TEXT CHECK (relationship_by IN ('user', 'proof')),
    relationship_deal_id TEXT REFERENCES deals (id),
    relationship_touch_id TEXT REFERENCES touches (id),
    relationship_quote TEXT,
    relationship_crm_link_id INTEGER REFERENCES crm_links (id),
    -- Atlas's guess without proof, shown as a one-tap suggestion, with the words behind it.
    relationship_guess TEXT CHECK (relationship_guess IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    relationship_guess_quote TEXT,
    -- The user's status word, if they set one.
    rep_status TEXT CHECK (rep_status IN ('former', 'dead')),
    -- A colleague as the user said it (1 yes, 0 no); NULL means worked out from the user's
    -- company domain.
    colleague INTEGER CHECK (colleague IN (0, 1)),
    -- Someone selling to the user.
    pitch INTEGER NOT NULL DEFAULT 0 CHECK (pitch IN (0, 1)),
    -- Left out of every draft, why, and who said so.
    left_out INTEGER NOT NULL DEFAULT 0 CHECK (left_out IN (0, 1)),
    left_out_why TEXT,
    left_out_by TEXT CHECK (left_out_by IN ('user', 'them')),
    -- How they came in: the user's sent mail, mail they sent, a meeting, the CRM, a CSV, the
    -- user's hand, an introduction or a merge.
    came_in TEXT NOT NULL CHECK (came_in IN (
        'mailbox_sent', 'inbound', 'meeting', 'crm', 'csv', 'user', 'intro', 'merge'
    )),
    introduced_by TEXT REFERENCES people (id),
    -- The person this record was merged into; it then shows nowhere.
    folded_into TEXT REFERENCES people (id),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    relationship_proved TEXT CHECK (relationship_proved IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    relationship_csv TEXT,
    added_at REAL,
    relationship_guess_dismissed TEXT CHECK (relationship_guess_dismissed IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    needs_reply TEXT CHECK (needs_reply IN ('yes', 'no', 'unclear')),
    needs_reply_quote TEXT
);

INSERT INTO people
    (rowid, id, first_name, last_name, title, department, company_id, linkedin, kind,
     relationship, relationship_by, relationship_deal_id, relationship_touch_id,
     relationship_quote, relationship_crm_link_id, relationship_guess, relationship_guess_quote,
     rep_status, colleague, pitch, left_out, left_out_why, left_out_by, came_in, introduced_by,
     folded_into, created_at, updated_at, relationship_proved, relationship_csv, added_at,
     relationship_guess_dismissed, needs_reply, needs_reply_quote)
SELECT kept_rowid, id, first_name, last_name, title, department, company_id, linkedin, kind,
    relationship, CASE relationship_by WHEN 'rep' THEN 'user' ELSE relationship_by END,
    relationship_deal_id, relationship_touch_id, relationship_quote, relationship_crm_link_id,
    relationship_guess, relationship_guess_quote, rep_status, colleague, pitch, left_out,
    left_out_why, CASE left_out_by WHEN 'rep' THEN 'user' ELSE left_out_by END,
    CASE came_in WHEN 'rep' THEN 'user' ELSE came_in END, introduced_by, folded_into, created_at,
    updated_at, relationship_proved, relationship_csv, added_at, relationship_guess_dismissed,
    needs_reply, needs_reply_quote
FROM people_kept;

DROP TABLE people_kept;

CREATE INDEX people_by_company ON people (company_id);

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

CREATE TRIGGER people_counted_on_insert AFTER INSERT ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER people_counted_on_update AFTER UPDATE ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER people_counted_on_delete AFTER DELETE ON people BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TABLE facts_kept AS SELECT * FROM facts;

DROP TABLE facts;

CREATE TABLE facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('person', 'company', 'deal')),
    subject_id TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    rank TEXT NOT NULL CHECK (rank IN ('user', 'own_words', 'company_crm', 'lookup')),
    -- Where it was seen, in words: "her email signature", "HubSpot contact 5512".
    seen_where TEXT NOT NULL DEFAULT '',
    touch_id TEXT REFERENCES touches (id),
    crm_link_id INTEGER REFERENCES crm_links (id),
    quote TEXT,
    seen_at REAL NOT NULL,
    recorded_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'current' CHECK (status IN ('current', 'outranked', 'dismissed'))
);

INSERT INTO facts
    (id, subject, subject_id, field, value, rank, seen_where, touch_id, crm_link_id, quote,
     seen_at, recorded_at, status)
SELECT id, subject, subject_id, field, value, CASE rank WHEN 'rep' THEN 'user' ELSE rank END,
    seen_where, touch_id, crm_link_id, quote, seen_at, recorded_at, status
FROM facts_kept;

DROP TABLE facts_kept;

CREATE INDEX facts_by_subject ON facts (subject, subject_id, field);

CREATE INDEX company_names_by_name ON facts (lower(value))
WHERE subject = 'company' AND field = 'name';

CREATE TRIGGER facts_counted_on_insert AFTER INSERT ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER facts_counted_on_update AFTER UPDATE ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER facts_counted_on_delete AFTER DELETE ON facts BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;
