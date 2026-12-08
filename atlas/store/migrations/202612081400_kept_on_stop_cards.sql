CREATE TABLE kept_on_stop_cards (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE
);
