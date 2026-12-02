-- The Rolodex: the rep's people, companies and deals as Atlas knows them, with every touch
-- between them (.scratch/rolodex/spec.md, The Rolodex's tables;
-- docs/adr/2026-10-10-atlas-keeps-its-own-rolodex.md). Nothing here is an AI opinion or a copy of
-- the timeline: when someone was last written to, who shows and on which tab are worked out on
-- read. Times are Unix seconds (REAL). Ids are short random strings with a kind prefix (p_ a
-- person, c_ a company, d_ a deal, t_ a touch, k_ a commitment); the rest are rowids. No row is
-- ever deleted, so the next read can't bring anyone back as a stranger.

CREATE TABLE companies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    website TEXT,
    industry TEXT,
    headcount INTEGER,
    linkedin TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

-- A company's web addresses, so one company is one company however many it has. A free-mail
-- domain (gmail.com and the like) is never here.
CREATE TABLE company_domains (
    domain TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies (id)
);

CREATE INDEX company_domains_by_company ON company_domains (company_id);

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
    -- What they are to the rep; NULL while nobody knows. Set by the rep's word, or with proof:
    -- a deal, a touch and its quote, or a CRM link.
    relationship TEXT CHECK (relationship IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    relationship_by TEXT CHECK (relationship_by IN ('rep', 'proof')),
    relationship_deal_id TEXT REFERENCES deals (id),
    relationship_touch_id TEXT REFERENCES touches (id),
    relationship_quote TEXT,
    relationship_crm_link_id INTEGER REFERENCES crm_links (id),
    -- Atlas's guess without proof, shown as a one-tap suggestion, with the words behind it.
    relationship_guess TEXT CHECK (relationship_guess IN (
        'client', 'prospect', 'partner', 'investor', 'advisor', 'vendor', 'personal', 'not_needed'
    )),
    relationship_guess_quote TEXT,
    -- The rep's status word, if they set one.
    rep_status TEXT CHECK (rep_status IN ('former', 'dead')),
    -- A colleague as the rep said it (1 yes, 0 no); NULL means worked out from the rep's
    -- company domain.
    colleague INTEGER CHECK (colleague IN (0, 1)),
    -- Someone selling to the rep.
    pitch INTEGER NOT NULL DEFAULT 0 CHECK (pitch IN (0, 1)),
    -- Left out of every draft, why, and who said so.
    left_out INTEGER NOT NULL DEFAULT 0 CHECK (left_out IN (0, 1)),
    left_out_why TEXT,
    left_out_by TEXT CHECK (left_out_by IN ('rep', 'them')),
    -- How they came in: the rep's sent mail, mail they sent, a meeting, the CRM, a CSV, the
    -- rep's hand, an introduction or a merge.
    came_in TEXT NOT NULL CHECK (came_in IN (
        'mailbox_sent', 'inbound', 'meeting', 'crm', 'csv', 'rep', 'intro', 'merge'
    )),
    introduced_by TEXT REFERENCES people (id),
    -- The person this record was merged into; it then shows nowhere.
    folded_into TEXT REFERENCES people (id),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX people_by_company ON people (company_id);

-- Every way to reach a person: an email address (lowercase), a phone or WhatsApp number (E.164),
-- a Slack account or a LinkedIn profile. One handle belongs to one person.
CREATE TABLE handles (
    id INTEGER PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES people (id),
    kind TEXT NOT NULL CHECK (kind IN ('email', 'phone', 'slack', 'whatsapp', 'linkedin')),
    value TEXT NOT NULL,
    -- The names seen with it, as a JSON array of strings, first seen first.
    names_seen TEXT NOT NULL DEFAULT '[]',
    -- When mail to it bounced.
    bounced_at REAL,
    created_at REAL NOT NULL,
    UNIQUE (kind, value)
);

CREATE INDEX handles_by_person ON handles (person_id);

-- The rep's other addresses at a connection (Gmail's send-as aliases); with every connected
-- address, they are the rep and never a person.
CREATE TABLE rep_aliases (
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    address TEXT NOT NULL,
    PRIMARY KEY (connection_id, address)
);

-- One time the rep and someone were in touch, stored once however many mailboxes or calendars
-- it was seen in. No email body is ever stored.
CREATE TABLE touches (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('email', 'meeting', 'call', 'note', 'message')),
    -- Whether the rep wrote (out) or was written to (in); none for a meeting or a note.
    direction TEXT NOT NULL CHECK (direction IN ('out', 'in', 'none')),
    at REAL NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    -- The connection it was first seen in.
    connection_id TEXT REFERENCES connections (id) ON DELETE SET NULL,
    -- What makes it one touch: the RFC Message-ID for email; the calendar event's id and start
    -- for a meeting; <crm>:<object>:<id> for CRM activity.
    source_key TEXT NOT NULL UNIQUE,
    -- The provider's thread (Outlook: conversation) it belongs to.
    thread_id TEXT,
    -- How many were on it: an email's To, CC and BCC (the rep included), a meeting's attendees.
    -- Over the rolodex settings' limits, it counts as writing to or meeting no one.
    headcount INTEGER NOT NULL DEFAULT 0,
    meeting_state TEXT CHECK (meeting_state IN ('on_calendar', 'held', 'cancelled')),
    deal_id TEXT REFERENCES deals (id),
    -- Only for notes: the rep's notes and the CRM's.
    text TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX touches_by_time ON touches (at);

-- Everyone in a touch but the rep, with their part in it and the handle it reached them by.
CREATE TABLE touch_people (
    touch_id TEXT NOT NULL REFERENCES touches (id),
    person_id TEXT NOT NULL REFERENCES people (id),
    role TEXT NOT NULL CHECK (role IN ('from', 'to', 'cc', 'bcc', 'attendee', 'organizer')),
    handle_id INTEGER REFERENCES handles (id),
    -- A meeting attendee's answer; NULL for anything else.
    response TEXT CHECK (response IN ('accepted', 'tentative', 'declined', 'needs_action')),
    PRIMARY KEY (touch_id, person_id, role)
);

CREATE INDEX touch_people_by_person ON touch_people (person_id);

CREATE TABLE deals (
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
    next_step_whose TEXT CHECK (next_step_whose IN ('rep', 'them')),
    lost_reason TEXT CHECK (lost_reason IN (
        'price', 'timing', 'competitor', 'no_budget', 'no_decision', 'went_silent', 'other'
    )),
    opened_at REAL NOT NULL,
    closed_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX deals_by_company ON deals (company_id);

CREATE TABLE deal_people (
    deal_id TEXT NOT NULL REFERENCES deals (id),
    person_id TEXT NOT NULL REFERENCES people (id),
    role TEXT CHECK (role IN ('champion', 'buyer', 'technical_evaluator', 'blocker')),
    PRIMARY KEY (deal_id, person_id)
);

CREATE INDEX deal_people_by_person ON deal_people (person_id);

-- Who owes what: opened and closed only with the words it came from (or the rep ticking it).
CREATE TABLE commitments (
    id TEXT PRIMARY KEY,
    whose TEXT NOT NULL CHECK (whose IN ('rep', 'theirs')),
    person_id TEXT NOT NULL REFERENCES people (id),
    deal_id TEXT REFERENCES deals (id),
    what TEXT NOT NULL,
    -- YYYY-MM-DD.
    due TEXT,
    touch_id TEXT REFERENCES touches (id),
    quote TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done', 'dropped')),
    closed_at REAL,
    closed_by TEXT CHECK (closed_by IN ('rep', 'quote')),
    closed_touch_id TEXT REFERENCES touches (id),
    closed_quote TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX commitments_by_person ON commitments (person_id, status);

-- Where each value came from. A filled value changes only for an equal or higher rank; the
-- losers stay as outranked rows, and a value the rep dismissed is never offered again.
CREATE TABLE facts (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('person', 'company', 'deal')),
    subject_id TEXT NOT NULL,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    rank TEXT NOT NULL CHECK (rank IN ('rep', 'own_words', 'company_crm', 'lookup')),
    -- Where it was seen, in words: "her email signature", "HubSpot contact 5512".
    seen_where TEXT NOT NULL DEFAULT '',
    touch_id TEXT REFERENCES touches (id),
    crm_link_id INTEGER REFERENCES crm_links (id),
    quote TEXT,
    seen_at REAL NOT NULL,
    recorded_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'current' CHECK (status IN ('current', 'outranked', 'dismissed'))
);

CREATE INDEX facts_by_subject ON facts (subject, subject_id, field);

-- The rep's own words on a person; Atlas never writes one.
CREATE TABLE labels (
    person_id TEXT NOT NULL REFERENCES people (id),
    label TEXT NOT NULL COLLATE NOCASE,
    created_at REAL NOT NULL,
    PRIMARY KEY (person_id, label)
);

-- Two records Atlas thinks are one person, and what the rep said; `moved` (JSON) is what a
-- merge moved, for undo.
CREATE TABLE merges (
    id INTEGER PRIMARY KEY,
    kept_id TEXT NOT NULL REFERENCES people (id),
    folded_id TEXT NOT NULL REFERENCES people (id),
    why TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('suggested', 'done', 'refused', 'undone')),
    moved TEXT,
    created_at REAL NOT NULL,
    changed_at REAL NOT NULL
);

CREATE INDEX merges_by_person ON merges (kept_id, folded_id);

-- A Rolodex record's twin in the rep's CRM, so Atlas knows exactly which record to change.
CREATE TABLE crm_links (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL CHECK (subject IN ('person', 'company', 'deal', 'touch')),
    subject_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    crm_object TEXT NOT NULL,
    crm_id TEXT NOT NULL,
    -- Whether the rep owns it in the CRM; Atlas never changes a teammate's record.
    rep_owns INTEGER NOT NULL DEFAULT 0 CHECK (rep_owns IN (0, 1)),
    crm_changed_at REAL,
    read_at REAL NOT NULL,
    UNIQUE (connection_id, crm_object, crm_id)
);

CREATE INDEX crm_links_by_subject ON crm_links (subject, subject_id);

-- How far reading has got in each connection, one row per thing read in it.
CREATE TABLE read_positions (
    connection_id TEXT NOT NULL REFERENCES connections (id) ON DELETE CASCADE,
    -- mail, calendar, or crm:<object>.
    what TEXT NOT NULL CHECK (what IN ('mail', 'calendar') OR what LIKE 'crm:%'),
    -- The provider's own changed-since marker (Gmail's history id, a Graph delta link), taken
    -- when the first read began, so nothing arriving during it is missed.
    marker TEXT,
    first_read_done INTEGER NOT NULL DEFAULT 0 CHECK (first_read_done IN (0, 1)),
    -- How far back the first read goes, and how far back it has reached; it reads newest first.
    reads_back_to REAL,
    reached REAL,
    read_at REAL,
    -- The last problem reading it, in the rep's words; NULL once a read goes through.
    problem TEXT,
    PRIMARY KEY (connection_id, what)
);
