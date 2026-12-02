-- A card of Atlas's own work may say it is useful only until a moment, with why
-- (.scratch/card-lifecycle/spec.md, "A card's end time"); `card_expiry` ends it at the earliest of
-- that moment, its Open item's deadline and the end of the user's working day. A table of its
-- own, not columns on execution_cards: the release before reads execution_cards with SELECT *
-- into a fixed record, which a new column would break, while it never reads this table.
CREATE TABLE card_useful_until (
    task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
    useful_until REAL NOT NULL,
    why TEXT NOT NULL
);
