-- The Rolodex says "user" where it said "rep" (.scratch/instructions-rewrite/spec.md, 3): whose a
-- promise is (`commitments.whose`), who ticked one closed (`commitments.closed_by`), whose move a
-- deal's next step is (`deals.next_step_whose`, and its facts), and the promises quoted in the
-- proactive context saved for them. Old values are migrated, never read both ways. A promise may
-- now depend on an event (`condition`, as its words say it): `condition_status` is met (the
-- promise is due) or failed (it no longer applies, and is closed by `closed_by` 'condition'),
-- with the later words that show it and their touch. SQLite changes a CHECK only by rebuilding,
-- so both tables are rebuilt with every column and rowid, and their indexes and counting triggers
-- (202610101701) made again; migrations run with foreign keys off, so the rows naming them stay.

CREATE TABLE commitments_rebuilt (
    id TEXT PRIMARY KEY,
    whose TEXT NOT NULL CHECK (whose IN ('user', 'theirs')),
    person_id TEXT NOT NULL REFERENCES people (id),
    deal_id TEXT REFERENCES deals (id),
    what TEXT NOT NULL,
    -- YYYY-MM-DD.
    due TEXT,
    touch_id TEXT REFERENCES touches (id),
    quote TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'dropped')),
    closed_at REAL,
    closed_by TEXT CHECK (closed_by IN ('user', 'quote', 'condition')),
    closed_touch_id TEXT REFERENCES touches (id),
    closed_quote TEXT,
    created_at REAL NOT NULL,
    -- The event the promise depends on ("if legal approves"), as its words say it.
    condition TEXT,
    condition_status TEXT CHECK (condition_status IN ('met', 'failed')),
    condition_at REAL,
    condition_touch_id TEXT REFERENCES touches (id),
    condition_quote TEXT,
    CHECK (condition_status IS NULL OR condition IS NOT NULL)
);

INSERT INTO commitments_rebuilt
    (rowid, id, whose, person_id, deal_id, what, due, touch_id, quote, status, closed_at,
     closed_by, closed_touch_id, closed_quote, created_at)
SELECT rowid, id, CASE whose WHEN 'rep' THEN 'user' ELSE whose END, person_id, deal_id, what, due,
    touch_id, quote, status, closed_at, CASE closed_by WHEN 'rep' THEN 'user' ELSE closed_by END,
    closed_touch_id, closed_quote, created_at
FROM commitments;

DROP TABLE commitments;

ALTER TABLE commitments_rebuilt RENAME TO commitments;

CREATE INDEX commitments_by_person ON commitments (person_id, status);

CREATE TRIGGER commitments_counted_on_insert AFTER INSERT ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER commitments_counted_on_update AFTER UPDATE ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER commitments_counted_on_delete AFTER DELETE ON commitments BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TABLE deals_rebuilt (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    company_id TEXT REFERENCES companies (id),
    -- Atlas's ladder; it moves forward only, and a won or lost deal never reopens.
    stage TEXT NOT NULL CHECK (stage IN (
        'contacted', 'replied', 'meeting', 'negotiating', 'won', 'lost'
    )),
    stage_changed_at REAL NOT NULL,
    -- The CRM's own stage label, kept beside Atlas's ladder.
    crm_stage TEXT,
    amount_cents INTEGER,
    currency TEXT,
    -- YYYY-MM-DD.
    close_date TEXT,
    next_step TEXT,
    next_step_due TEXT,
    next_step_whose TEXT CHECK (next_step_whose IN ('user', 'them')),
    lost_reason TEXT CHECK (lost_reason IN (
        'price', 'timing', 'competitor', 'no_budget', 'no_decision', 'went_silent', 'other'
    )),
    opened_at REAL NOT NULL,
    closed_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

INSERT INTO deals_rebuilt
    (rowid, id, name, company_id, stage, stage_changed_at, crm_stage, amount_cents, currency,
     close_date, next_step, next_step_due, next_step_whose, lost_reason, opened_at, closed_at,
     created_at, updated_at)
SELECT rowid, id, name, company_id, stage, stage_changed_at, crm_stage, amount_cents, currency,
    close_date, next_step, next_step_due,
    CASE next_step_whose WHEN 'rep' THEN 'user' ELSE next_step_whose END, lost_reason, opened_at,
    closed_at, created_at, updated_at
FROM deals;

DROP TABLE deals;

ALTER TABLE deals_rebuilt RENAME TO deals;

CREATE INDEX deals_by_company ON deals (company_id);

CREATE TRIGGER deals_counted_on_insert AFTER INSERT ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deals_counted_on_update AFTER UPDATE ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

CREATE TRIGGER deals_counted_on_delete AFTER DELETE ON deals BEGIN
    UPDATE rolodex_changes SET count = count + 1;
END;

UPDATE facts SET value = 'user'
WHERE subject = 'deal' AND field = 'next_step_whose' AND value = 'rep';

UPDATE proactive_observations
SET context_json = json_set(context_json, '$.commitment.whose', 'user')
WHERE source = 'atlas.commitment' AND json_valid(context_json)
    AND json_extract(context_json, '$.commitment.whose') = 'rep';

UPDATE proactive_observations
SET context_json = json_set(context_json, '$.commitment.closed_by', 'user')
WHERE source = 'atlas.commitment' AND json_valid(context_json)
    AND json_extract(context_json, '$.commitment.closed_by') = 'rep';
