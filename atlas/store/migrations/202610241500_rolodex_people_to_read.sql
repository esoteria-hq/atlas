-- The Rolodex's list of people to read (atlas/store/rolodex_to_read.py): everyone on the user's
-- mail and meetings (rolodex_item_people), each read up to their newest item once a reading
-- gave them a page or a `not kept` heading after reading every thread it was handed for them.
CREATE TABLE rolodex_to_read (
    address TEXT PRIMARY KEY,
    -- Their newest item, kept as the envelopes are (rolodex_envelopes), so the list is read
    -- without adding up every item.
    last_at REAL NOT NULL DEFAULT 0,
    -- Every item up to this time is read for them.
    read_upto REAL NOT NULL DEFAULT 0,
    -- What the last reading that read them all decided: a page or not kept.
    outcome TEXT CHECK (outcome IS NULL OR outcome IN ('kept', 'not_kept')),
    -- The reading they are given to now, the threads it was given for them (JSON
    -- [[connection id, thread id]]) and the newest item it was given.
    given_to TEXT,
    given TEXT NOT NULL DEFAULT '[]',
    given_upto REAL NOT NULL DEFAULT 0,
    -- How many headings log.md had then: only a `not kept` heading after them settles them.
    given_log INTEGER NOT NULL DEFAULT 0,
    -- Readings given them that didn't read them all, since `tries_upto` (their newest item then).
    tries INTEGER NOT NULL DEFAULT 0,
    tries_upto REAL NOT NULL DEFAULT 0
);
-- Each email thread a Rolodex reading read (email_read_thread in its run).
CREATE TABLE rolodex_threads_read (
    task_id TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id, thread_id)
);
