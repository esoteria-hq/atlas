-- What each approval card is worth, worked out from the Rolodex's deals when it was proposed
-- (atlas/store/worth.py): one row per card that reaches someone on an open deal with an amount;
-- a card with no row is an answer. The amount keeps its deal's currency. No foreign key: the
-- approvals table is rebuilt whenever its kinds change, which would empty this one.
CREATE TABLE card_worth (
    card_id TEXT PRIMARY KEY,
    deal_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    -- ISO 4217, such as USD.
    currency TEXT NOT NULL,
    book TEXT NOT NULL CHECK (book IN ('grow', 'save')),
    basis TEXT NOT NULL,
    how TEXT NOT NULL,
    source TEXT,
    set_at REAL NOT NULL
);
