-- A Sales quote's money and supplier records are the Atlas balance's, not the chat's
-- (docs/adr/2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md): deleting
-- the chat a quote was paid in deletes its card, but never its lookups (which count toward the
-- Blitz share), the pauses they met, its Atlas mailbox order and mailboxes (which Instantly bills
-- until Atlas ends them), its renewals, or what Atlas has to tell the rep of their end. SQLite
-- drops a foreign key only by rebuilding the table; every column, CHECK, row and rowid is kept, and
-- each quote is named by its card's id as the balance's entries name it, with no foreign key.

CREATE TABLE sales_quote_lookups_kept (
    id INTEGER PRIMARY KEY,
    -- The Sales quote's card (gone with its chat, the lookup kept).
    quote_id TEXT NOT NULL,
    step TEXT NOT NULL,
    found INTEGER NOT NULL CHECK (found >= 0),
    records INTEGER NOT NULL CHECK (records >= 0),
    at REAL NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'answered'
        CHECK (outcome IN ('asking', 'answered', 'uncharged')),
    asked INTEGER NOT NULL DEFAULT 0 CHECK (asked >= 0)
);
INSERT INTO sales_quote_lookups_kept (id, quote_id, step, found, records, at, outcome, asked)
SELECT id, quote_id, step, found, records, at, outcome, asked FROM sales_quote_lookups;
DROP TABLE sales_quote_lookups;
ALTER TABLE sales_quote_lookups_kept RENAME TO sales_quote_lookups;
CREATE INDEX sales_quote_lookups_by_quote ON sales_quote_lookups (quote_id, step);
CREATE INDEX sales_quote_lookups_by_time ON sales_quote_lookups (at);

CREATE TABLE atlas_lookup_pauses_kept (
    id INTEGER PRIMARY KEY,
    quote_id TEXT NOT NULL,
    at REAL NOT NULL,
    until REAL NOT NULL
);
INSERT INTO atlas_lookup_pauses_kept (id, quote_id, at, until)
SELECT id, quote_id, at, until FROM atlas_lookup_pauses;
DROP TABLE atlas_lookup_pauses;
ALTER TABLE atlas_lookup_pauses_kept RENAME TO atlas_lookup_pauses;
CREATE INDEX atlas_lookup_pauses_by_end ON atlas_lookup_pauses (until);

-- An order also keeps its quote's lines (the card's `lines`, a JSON list), which its months and
-- domain years are charged within, so an order found after its chat was deleted is charged
-- right.
CREATE TABLE atlas_mailbox_orders_kept (
    id TEXT PRIMARY KEY,
    quote_id TEXT NOT NULL UNIQUE,
    connection_id TEXT NOT NULL,
    domains TEXT NOT NULL,
    months INTEGER NOT NULL CHECK (months > 0),
    state TEXT NOT NULL CHECK (state IN ('asking', 'unknown', 'placed', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 1,
    asked_at REAL NOT NULL,
    look_at REAL,
    problem TEXT,
    mailboxes_charged INTEGER,
    domains_charged INTEGER,
    absent_looks INTEGER NOT NULL DEFAULT 0 CHECK (absent_looks >= 0),
    lines TEXT
);
INSERT INTO atlas_mailbox_orders_kept
    (rowid, id, quote_id, connection_id, domains, months, state, attempts, asked_at, look_at,
     problem, mailboxes_charged, domains_charged, absent_looks, lines)
SELECT o.rowid, o.id, o.quote_id, o.connection_id, o.domains, o.months, o.state, o.attempts,
    o.asked_at, o.look_at, o.problem, o.mailboxes_charged, o.domains_charged, o.absent_looks,
    (SELECT json_extract(a.payload, '$.lines') FROM approvals a WHERE a.id = o.quote_id)
FROM atlas_mailbox_orders o;
DROP TABLE atlas_mailbox_orders;
ALTER TABLE atlas_mailbox_orders_kept RENAME TO atlas_mailbox_orders;
CREATE INDEX atlas_mailbox_orders_by_state ON atlas_mailbox_orders (state, look_at);

CREATE TABLE atlas_mailbox_renewals_kept (
    quote_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES atlas_mailbox_orders (id) ON DELETE CASCADE,
    renews REAL NOT NULL,
    offered_at REAL NOT NULL,
    paid_at REAL,
    months INTEGER,
    mailboxes INTEGER,
    domains INTEGER,
    mailboxes_charged INTEGER,
    domains_charged INTEGER,
    ends_at REAL,
    UNIQUE (order_id, renews)
);
INSERT INTO atlas_mailbox_renewals_kept
    (quote_id, order_id, renews, offered_at, paid_at, months, mailboxes, domains,
     mailboxes_charged, domains_charged, ends_at)
SELECT quote_id, order_id, renews, offered_at, paid_at, months, mailboxes, domains,
    mailboxes_charged, domains_charged, ends_at
FROM atlas_mailbox_renewals;
DROP TABLE atlas_mailbox_renewals;
ALTER TABLE atlas_mailbox_renewals_kept RENAME TO atlas_mailbox_renewals;

-- What Atlas has to tell the rep keeps its words when the chat it was for is deleted: its chat is
-- then NULL, and Atlas says it in a chat of the purchase's own.
CREATE TABLE atlas_mailbox_notices_kept (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES atlas_mailbox_orders (id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    words TEXT NOT NULL,
    told_at REAL
);
INSERT INTO atlas_mailbox_notices_kept (id, order_id, session_id, task_id, words, told_at)
SELECT id, order_id, session_id, task_id, words, told_at FROM atlas_mailbox_notices;
DROP TABLE atlas_mailbox_notices;
ALTER TABLE atlas_mailbox_notices_kept RENAME TO atlas_mailbox_notices;
CREATE INDEX atlas_mailbox_notices_untold ON atlas_mailbox_notices (order_id, told_at);
