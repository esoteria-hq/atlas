-- Weekly Sales pipeline snapshots for real W1..W8 velocity trends (never fabricated).

CREATE TABLE IF NOT EXISTS sales_pipeline_snapshots (
    week_key TEXT NOT NULL,
    currency TEXT NOT NULL,
    total_amount REAL NOT NULL,
    deal_count INTEGER NOT NULL,
    closing_amount REAL NOT NULL,
    closing_count INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (week_key, currency)
);
CREATE INDEX IF NOT EXISTS idx_sales_pipeline_snapshots_currency_week
    ON sales_pipeline_snapshots (currency, week_key DESC);
