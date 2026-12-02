-- The envelopes of the user's mail and the meetings on their calendar, read for the Rolodex's
-- list of people (atlas/store/rolodex_envelopes.py, .scratch/rolodex-every-person/spec.md): who,
-- when, what about and which thread; never a body. Each connection's mail and calendar is read
-- back three years once, then caught up on what is new.
CREATE TABLE rolodex_envelope_reads (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    part TEXT NOT NULL CHECK (part IN ('mail', 'calendar')),
    -- When the connection this read is for was made: connected again, its gap is read again.
    connected_at REAL NOT NULL,
    reads_back_to REAL NOT NULL,
    -- The oldest time read back to so far, and where the next page of the read back starts.
    reached REAL,
    cursor TEXT,
    back_done INTEGER NOT NULL DEFAULT 0,
    -- When what is new was last read, once the read back is done.
    looked_at REAL NOT NULL DEFAULT 0,
    problem TEXT,
    PRIMARY KEY (connection_id, part)
);
CREATE TABLE rolodex_items (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('email', 'meeting')),
    -- The provider's id for the message, or for the meeting's occurrence.
    item_id TEXT NOT NULL,
    -- An email's thread; a meeting's series (its iCalendar UID), or its own id.
    thread TEXT NOT NULL,
    at REAL NOT NULL,
    subject TEXT NOT NULL,
    -- An email's sender, a meeting's organizer; and whether that is the user.
    sender TEXT NOT NULL DEFAULT '',
    from_user INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (connection_id, kind, item_id)
);
CREATE INDEX rolodex_items_by_thread ON rolodex_items (connection_id, kind, thread);
-- Everyone on an item but the user: the sender and every recipient of an email, the organizer
-- and every guest of a meeting.
CREATE TABLE rolodex_item_people (
    connection_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    address TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('from', 'to', 'cc', 'bcc', 'organizer', 'attendee')),
    PRIMARY KEY (connection_id, kind, item_id, address),
    FOREIGN KEY (connection_id, kind, item_id)
        REFERENCES rolodex_items (connection_id, kind, item_id) ON DELETE CASCADE
);
CREATE INDEX rolodex_item_people_by_address ON rolodex_item_people (address);
