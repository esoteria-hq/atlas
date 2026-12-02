-- The Routine card a conversation shows (a chat, a Compose ask, a card's discussion): each routine
-- the `routine` tool saved or changed there, once, from when it was first shown
-- (atlas/store/routine_cards.py). Saving needs no yes, so this replaces the proposal cards
-- routine_proposals held; that table stays for a run's change to its own routine until it goes.
CREATE TABLE routine_cards (
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    routine_id TEXT NOT NULL REFERENCES routines (id) ON DELETE CASCADE,
    shown_at REAL NOT NULL,
    PRIMARY KEY (session_id, routine_id)
);
