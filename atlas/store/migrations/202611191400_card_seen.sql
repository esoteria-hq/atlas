-- When each card first came on screen in a focused window on Needs you or Home (GLOSSARY: Seen),
-- keyed as card_dismissals keys a card: an Atlas card by its task id, an approval card by its
-- card id (atlas/store/card_seen.py). Only the first time is kept; the Cards log reads it.
CREATE TABLE card_seen (
    card_id TEXT NOT NULL,
    card TEXT NOT NULL CHECK (card IN ('atlas', 'approval')),
    seen_at REAL NOT NULL,
    PRIMARY KEY (card_id, card)
);
CREATE INDEX card_seen_by_time ON card_seen (seen_at);
