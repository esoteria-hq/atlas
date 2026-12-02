-- What the AI reading found the mail leaves unsettled about someone (two amounts, a promise that
-- may have been withdrawn, a stage it can't place), kept on their record with the words on each
-- side (`evidence`: a JSON array of {"quote", "touch_id"}), and what a short read answered about
-- the unanswered email of someone who only wrote in (`people.needs_reply`: yes, no or unclear,
-- with the words that show it), apart from whether they pitch
-- (.scratch/instructions-rewrite/design/part2/group_9.json, 9.0 and 9.1).

CREATE TABLE rolodex_unclear (
    id INTEGER PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES people (id),
    about TEXT NOT NULL,
    what TEXT NOT NULL,
    evidence TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX rolodex_unclear_by_person ON rolodex_unclear (person_id);

CREATE TRIGGER rolodex_unclear_counted_on_insert AFTER INSERT ON rolodex_unclear BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER rolodex_unclear_counted_on_update AFTER UPDATE ON rolodex_unclear BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

ALTER TABLE people ADD COLUMN needs_reply TEXT CHECK (needs_reply IN ('yes', 'no', 'unclear'));
ALTER TABLE people ADD COLUMN needs_reply_quote TEXT;
