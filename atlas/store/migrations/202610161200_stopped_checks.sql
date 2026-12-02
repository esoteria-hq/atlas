-- The things Atlas follows with no run of their own (an offer, a promise, a job, an Open item past
-- its deadline) whose stuck card the rep stopped, by the card's key: no stuck card is raised for
-- one again until it goes well (`stuck_cards.withdraw`).
CREATE TABLE stopped_checks (
    key TEXT PRIMARY KEY,
    stopped_at REAL NOT NULL
);
