-- The day's starters an empty new chat offers (.scratch/personal-suggestions/spec.md, decision
-- 6), written ahead by one side call and kept here: one row, the starters with what they were
-- written from (the user's day, a hash of who the user is, and the facts of their day each
-- from-the-day starter may rest on), when they were written, and while a call for new ones goes,
-- when it began; and when the last call failed.
CREATE TABLE day_starters (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    -- YYYY-MM-DD on the user's clock; '' while none was written.
    day TEXT NOT NULL DEFAULT '',
    user_key TEXT NOT NULL DEFAULT '',
    -- A hash of the suggestions picked lately and the starters ignored, as the call read them.
    history_key TEXT NOT NULL DEFAULT '',
    -- JSON list of the day's facts, as the call read them.
    facts TEXT NOT NULL DEFAULT '[]',
    -- JSON {"from_day": [{icon, words, line, rests_on}], "to_try": [{icon, label, starts}]}.
    starters TEXT NOT NULL DEFAULT '{}',
    written_at REAL,
    preparing_at REAL,
    failed_at REAL
);
