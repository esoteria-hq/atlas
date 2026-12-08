-- Each History change that put a figure the user gave a card on its deal's Rolodex page, with the
-- words it said ("the Acme pilot is worth $30,000"), so once no waiting card carries the user's
-- figure for that deal they are undone, newest first, and no other change.
CREATE TABLE card_deal_changes (
    deal_id TEXT NOT NULL,
    change TEXT NOT NULL,
    said TEXT NOT NULL,
    PRIMARY KEY (deal_id, change)
);
