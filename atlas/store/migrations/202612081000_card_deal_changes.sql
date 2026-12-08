-- Each History change that put the user's figure for a card on its deal's Rolodex page, with the
-- words it said ("the Acme pilot is worth $30,000"), so forgetting the figure undoes them newest
-- first and no other change.
CREATE TABLE card_deal_changes (
    card_id TEXT NOT NULL,
    change TEXT NOT NULL,
    said TEXT NOT NULL,
    PRIMARY KEY (card_id, change)
);
