-- Each time the computer slept while Atlas was set to run on it, as its kernel counted the sleep,
-- and what Atlas set going to catch up as it woke (`store.computer_sleeps`). The catch-up's state
-- is read from the work itself (routine runs, rounds, source reads), never stored here.
CREATE TABLE computer_sleeps (
    id TEXT PRIMARY KEY,
    slept_seconds REAL NOT NULL,
    woke_at REAL NOT NULL,
    -- 'running': Atlas was running as the computer slept and woke; 'starting': Atlas found the
    -- sleep as it started, so when the computer woke isn't known.
    noticed TEXT NOT NULL CHECK (noticed IN ('running', 'starting')),
    -- The Round slot current as the computer woke; NULL outside the user's day or with rounds off.
    round_slot_at REAL
);
CREATE INDEX computer_sleeps_by_wake ON computer_sleeps (woke_at);

-- Each routine with runs due while the computer slept: the first of them and how many.
CREATE TABLE computer_sleep_routines (
    sleep_id TEXT NOT NULL REFERENCES computer_sleeps (id) ON DELETE CASCADE,
    routine_id TEXT NOT NULL,
    first_slot REAL NOT NULL,
    slots INTEGER NOT NULL,
    PRIMARY KEY (sleep_id, routine_id)
);

-- Each source reader woken to read on from its cursor, and the wake's generation, which its read
-- acknowledges (`source_wakes`).
CREATE TABLE computer_sleep_sources (
    sleep_id TEXT NOT NULL REFERENCES computer_sleeps (id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    product TEXT NOT NULL,
    generation INTEGER NOT NULL,
    PRIMARY KEY (sleep_id, connection_id, product)
);

-- The kernel's count of time asleep as Atlas last read it, and when this boot began, so a sleep
-- across Atlas's own restart is still found (one row).
CREATE TABLE sleep_gauge (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    boot_at REAL NOT NULL,
    asleep REAL NOT NULL
);
