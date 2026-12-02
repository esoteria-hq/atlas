-- Times the rep offered a guest by email from Find a time (atlas/store/offers.py): the email's card,
-- the times, and, once the email went, its thread, which the engine's `calendar.offers` job reads
-- for the guest's pick. Times are Unix seconds (REAL); blocks and seen are JSON.
CREATE TABLE offers (
    id TEXT PRIMARY KEY,
    -- The hidden session holding the offer's cards: the email, then the booking.
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    card_id TEXT NOT NULL REFERENCES approvals (id) ON DELETE CASCADE,
    guests TEXT NOT NULL,
    -- [{"start": ISO, "end": ISO}], two or three, soonest first.
    blocks TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    -- The email's thread once it was sent and found; NULL until then.
    thread_id TEXT,
    -- The provider's ids of the replies already read for a pick.
    seen TEXT NOT NULL DEFAULT '[]',
    booking_card_id TEXT REFERENCES approvals (id) ON DELETE SET NULL,
    -- Why Atlas stopped following it; NULL while it follows the thread.
    ended TEXT CHECK (ended IN ('picked', 'expired', 'not_sent'))
);

CREATE INDEX offers_open ON offers (ended, created_at);

-- Following offered times: every 15 minutes while an offer is open, resting otherwise (next run
-- 9999-12-31) until a new offer makes it due. Run by the engine (`atlas serve`), which publishes the
-- booking card it proposes to the rep at once.
INSERT INTO jobs (id, kind, every_seconds, next_run_at)
VALUES ('calendar.offers', 'calendar.offers', 900, 253402300799);
