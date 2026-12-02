-- The rep can ask for an Atlas mailbox purchase's renewal quote again while its mailboxes haven't
-- ended (atlas/store/atlas_mailbox_renewals.py): one dismissed, or whose Pay failed, no longer
-- keeps them from being renewed. So an end may have several renewal quotes, no longer one, and each
-- says whether the rep asked for it (`asked`) or Atlas offered it by itself a week before the end,
-- which it does once for each end. Every column and row is kept; the table is rebuilt to drop the
-- one-per-end UNIQUE.
CREATE TABLE atlas_mailbox_renewals_again (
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
    asked INTEGER NOT NULL DEFAULT 0 CHECK (asked IN (0, 1))
);
INSERT INTO atlas_mailbox_renewals_again
    (rowid, quote_id, order_id, renews, offered_at, paid_at, months, mailboxes, domains,
     mailboxes_charged, domains_charged, ends_at)
SELECT rowid, quote_id, order_id, renews, offered_at, paid_at, months, mailboxes, domains,
    mailboxes_charged, domains_charged, ends_at
FROM atlas_mailbox_renewals;
DROP TABLE atlas_mailbox_renewals;
ALTER TABLE atlas_mailbox_renewals_again RENAME TO atlas_mailbox_renewals;
CREATE INDEX atlas_mailbox_renewals_by_end ON atlas_mailbox_renewals (order_id, renews);
