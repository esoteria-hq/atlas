-- What a source reader saw and deliberately did not keep as an Observation, and why (GLOSSARY:
-- Passed over): enough to tell "never seen" from "seen and passed over", never an item's body.
-- Kept 90 days like Observations; gone with its connection and by Forget everything
-- (.scratch/proactivity-explained/spec.md).
CREATE TABLE passed_over (
    id INTEGER PRIMARY KEY,
    -- NULL for a source of no connection (a custom webhook's routine).
    connection_id TEXT REFERENCES connections(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    -- The kind of item: mail, a Slack thread, a Linear issue, an event, a file…
    source TEXT NOT NULL,
    item_id TEXT NOT NULL,
    -- Its thread, channel, calendar, drive or issue; '' when none.
    container TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    happened_at REAL NOT NULL,
    reason TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    UNIQUE (connection_id, source, item_id, reason)
);
CREATE INDEX passed_over_by_time ON passed_over(recorded_at);
