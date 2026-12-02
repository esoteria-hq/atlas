-- Atlas mailboxes (atlas/store/atlas_mailboxes.py): each order a paid Sales quote made of Atlas
-- mailboxes, at most one a quote, and each mailbox it bought.
CREATE TABLE atlas_mailbox_orders (
    id TEXT PRIMARY KEY,
    -- The Sales quote's card that paid for it.
    quote_id TEXT NOT NULL UNIQUE REFERENCES approvals (id) ON DELETE CASCADE,
    -- The Atlas-supplied connection (the rep's workspace) it was ordered in.
    connection_id TEXT NOT NULL,
    -- The pre-warmed domains ordered, a JSON list, and the months paid for.
    domains TEXT NOT NULL,
    months INTEGER NOT NULL CHECK (months > 0),
    -- asking: being placed now; unknown: placed or not, nobody knows yet, so its quote's hold
    -- stays and Instantly's orders are read before it is ever asked again; placed; failed:
    -- refused or never placed, nothing charged.
    state TEXT NOT NULL CHECK (state IN ('asking', 'unknown', 'placed', 'failed')),
    -- How many times it was asked of Instantly.
    attempts INTEGER NOT NULL DEFAULT 1,
    -- Unix seconds, on the engine's clock: when it was first asked, and when an unknown order is
    -- next looked for among Instantly's orders.
    asked_at REAL NOT NULL,
    look_at REAL,
    -- Why it failed, in the rep's words.
    problem TEXT,
    -- Once placed: what its mailboxes and its domains were charged, in millionths of a dollar.
    mailboxes_charged INTEGER,
    domains_charged INTEGER
);

CREATE INDEX atlas_mailbox_orders_by_state ON atlas_mailbox_orders (state, look_at);

CREATE TABLE atlas_mailboxes (
    address TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES atlas_mailbox_orders (id) ON DELETE CASCADE,
    months INTEGER NOT NULL CHECK (months > 0),
    -- Unix seconds: the end of the months paid for.
    ends_at REAL NOT NULL,
    -- ordered: bought, not yet sending; ready: a sending account that is active, its warm-up
    -- running and its setup done; ending: its end is near and it isn't renewed; ended.
    state TEXT NOT NULL CHECK (state IN ('ordered', 'ready', 'ending', 'ended')),
    -- Whether Instantly's sending account carries the rep's name.
    named INTEGER NOT NULL DEFAULT 0 CHECK (named IN (0, 1))
);

CREATE INDEX atlas_mailboxes_by_order ON atlas_mailboxes (order_id);
