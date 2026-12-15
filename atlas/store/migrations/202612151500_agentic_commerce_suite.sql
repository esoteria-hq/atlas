-- Feature #10: Vault payment cards, 14-day persistent in-chat shopping cart,
-- 4-stage commerce deliveries with superseded scan folding, commerce watches
-- (price drop, restock, bounded Buy then rules, trial watchdog), and spend log.
-- `db.migrate()` wraps this script with PRAGMA foreign_keys=OFF around the
-- transaction so rebuilding `vault_entries` preserves `vault_new_passwords`.

CREATE TABLE vault_entries_new (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('contact', 'login', 'payment_card')),
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    signing_up_in TEXT
);

INSERT INTO vault_entries_new (id, kind, sealed, created_at, updated_at, signing_up_in)
SELECT id, kind, sealed, created_at, updated_at, signing_up_in FROM vault_entries;

DROP TABLE vault_entries;
ALTER TABLE vault_entries_new RENAME TO vault_entries;

CREATE TABLE shopping_cart_items (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    store_name TEXT NOT NULL,
    store_domain TEXT NOT NULL,
    product_name TEXT NOT NULL,
    variant_label TEXT NOT NULL DEFAULT '',
    product_url TEXT NOT NULL,
    unit_price_minor INTEGER NOT NULL CHECK (unit_price_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    original_price_minor INTEGER NOT NULL DEFAULT 0 CHECK (original_price_minor >= 0),
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
    image_data_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (
        status IN ('active', 'checking_out', 'ordered', 'removed')
    ),
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE INDEX idx_shopping_cart_session_status
ON shopping_cart_items (session_id, status, expires_at);

CREATE TABLE commerce_deliveries (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL DEFAULT '',
    routine_id TEXT NOT NULL DEFAULT '',
    merchant TEXT NOT NULL,
    order_number TEXT NOT NULL,
    item_summary TEXT NOT NULL,
    carrier TEXT NOT NULL,
    tracking_url TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (
        stage IN ('ordered', 'shipped', 'out_for_delivery', 'delivered', 'delayed', 'cancelled')
    ),
    status_headline TEXT NOT NULL,
    arrival_text TEXT NOT NULL DEFAULT '',
    latest_scan TEXT NOT NULL DEFAULT '',
    previous_updates_json TEXT NOT NULL DEFAULT '[]',
    superseded_count INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE UNIQUE INDEX idx_commerce_deliveries_merchant_order
ON commerce_deliveries (merchant, order_number);

CREATE TABLE commerce_watches (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL DEFAULT '',
    routine_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL CHECK (
        kind IN ('price_drop', 'restock', 'buy_then', 'subscription_trial')
    ),
    title TEXT NOT NULL,
    merchant TEXT NOT NULL,
    product_url TEXT NOT NULL,
    target_price_minor INTEGER NOT NULL DEFAULT 0,
    current_price_minor INTEGER NOT NULL DEFAULT 0,
    ceiling_price_minor INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    savings_minor INTEGER NOT NULL DEFAULT 0,
    seller_lock TEXT NOT NULL DEFAULT '',
    payment_card_id TEXT NOT NULL DEFAULT '',
    renew_at REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'active' CHECK (
        status IN (
            'active',
            'paused',
            'paused_over_ceiling',
            'triggered',
            'completed',
            'expired'
        )
    ),
    last_checked_at REAL NOT NULL DEFAULT 0.0,
    last_note TEXT NOT NULL DEFAULT '',
    expires_at REAL NOT NULL DEFAULT 0.0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX idx_commerce_watches_status
ON commerce_watches (status, updated_at DESC);

CREATE TABLE commerce_spend_log (
    id TEXT PRIMARY KEY,
    month_key TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    kind TEXT NOT NULL CHECK (
        kind IN (
            'order',
            'promo_code',
            'cheaper_store',
            'direct_booking',
            'price_match',
            'subscription_cancel',
            'refund'
        )
    ),
    merchant TEXT NOT NULL,
    item TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    order_number TEXT NOT NULL DEFAULT '',
    proof_url TEXT NOT NULL DEFAULT '',
    approval_id TEXT NOT NULL DEFAULT ''
);

CREATE INDEX idx_commerce_spend_log_month
ON commerce_spend_log (month_key, recorded_at DESC);
