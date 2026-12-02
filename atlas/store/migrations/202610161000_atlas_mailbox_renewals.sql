-- Renewing and ending Atlas mailboxes (atlas/store/atlas_mailbox_renewals.py): each renewal Sales
-- quote Atlas offered a purchase, one for each end of its months, and once paid what it renewed;
-- what Atlas has to tell the rep in a chat when a purchase ends unrenewed; and a job of its own for
-- every purchase placed, which the engine runs a week before its end and again at it.
CREATE TABLE atlas_mailbox_renewals (
    -- The renewal Quote card.
    quote_id TEXT PRIMARY KEY REFERENCES approvals (id) ON DELETE CASCADE,
    order_id TEXT NOT NULL REFERENCES atlas_mailbox_orders (id) ON DELETE CASCADE,
    -- Unix seconds: the end it renews, and when Atlas offered it.
    renews REAL NOT NULL,
    offered_at REAL NOT NULL,
    -- Once paid: when, the months it added, the mailboxes and domains it renewed, what each was
    -- charged (millionths of a dollar) and the end it moved them to.
    paid_at REAL,
    months INTEGER,
    mailboxes INTEGER,
    domains INTEGER,
    mailboxes_charged INTEGER,
    domains_charged INTEGER,
    ends_at REAL,
    UNIQUE (order_id, renews)
);

CREATE TABLE atlas_mailbox_notices (
    id INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES atlas_mailbox_orders (id) ON DELETE CASCADE,
    -- The chat it is said in, and the task its notification is on.
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    words TEXT NOT NULL,
    -- Unix seconds: when Atlas said it there; NULL until the chat was free to.
    told_at REAL
);

CREATE INDEX atlas_mailbox_notices_untold ON atlas_mailbox_notices (order_id, told_at);

-- Every purchase placed before this migration follows its end from now on.
INSERT INTO jobs (id, kind, every_seconds, next_run_at)
SELECT 'atlas_mailboxes.renewal:' || o.id, 'atlas_mailboxes.renewal', 600,
    coalesce((SELECT max(m.ends_at) FROM atlas_mailboxes m WHERE m.order_id = o.id), 0) - 604800
FROM atlas_mailbox_orders o WHERE o.state = 'placed';
