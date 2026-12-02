CREATE TABLE research_charges (
    reservation_id TEXT PRIMARY KEY REFERENCES call_allowances(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    unit_bound INTEGER NOT NULL CHECK(unit_bound > 0),
    provider_units INTEGER CHECK(provider_units >= 0),
    unit_usd REAL NOT NULL CHECK(unit_usd > 0),
    rate_date TEXT NOT NULL,
    evidence TEXT
);
