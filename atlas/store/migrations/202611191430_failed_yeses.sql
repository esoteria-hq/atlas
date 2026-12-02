-- A yes that failed on a card of Atlas's own work, kept beside its Open item
-- (.scratch/proactivity-lessons/spec.md, "When a yes fails"): when the user said yes, when it
-- failed and why, and Atlas's one try of its own: `retry` (`proactive_lifecycles.FAILED_YESES`),
-- when it is due and when it began. A card that ended `sent` with `retried_at` set went on
-- Atlas's try.
CREATE TABLE failed_yeses (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    approved_at REAL NOT NULL,
    failed_at REAL NOT NULL,
    why TEXT NOT NULL,
    retry TEXT NOT NULL
        CHECK(retry IN ('none','due','going','went','failed_again','unknown','not_tried')),
    retry_at REAL,
    retried_at REAL
);
CREATE INDEX failed_yeses_due ON failed_yeses(retry_at) WHERE retry = 'due';
