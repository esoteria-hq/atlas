-- A card's worth as Atlas worked it out (`said_by` 'atlas') and the rep's own figure for it
-- ('rep', approval.value), side by side: the rep's replaces Atlas's wherever the card's worth is
-- read, and clearing it brings Atlas's back. A rep's figure on a card with no deal behind it has
-- no deal (NULL). Rebuilt, since SQLite can't change a primary key or drop NOT NULL in place.
CREATE TABLE card_worth_new (
    card_id TEXT NOT NULL,
    said_by TEXT NOT NULL CHECK (said_by IN ('atlas', 'rep')),
    deal_id TEXT,
    amount_cents INTEGER NOT NULL,
    -- ISO 4217, such as USD.
    currency TEXT NOT NULL,
    book TEXT NOT NULL CHECK (book IN ('grow', 'save')),
    basis TEXT NOT NULL,
    how TEXT NOT NULL,
    source TEXT,
    set_at REAL NOT NULL,
    PRIMARY KEY (card_id, said_by)
);
INSERT INTO card_worth_new
    SELECT card_id, 'atlas', deal_id, amount_cents, currency, book, basis, how, source, set_at
    FROM card_worth;
DROP TABLE card_worth;
ALTER TABLE card_worth_new RENAME TO card_worth;
