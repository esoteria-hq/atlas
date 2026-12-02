-- Info cards shown by id, Grok Bot's way (docs/adr/2026-11-07-info-cards-show-by-id.md): a tool
-- that found something (a Hacker News story, a Reddit post, a feed's entry) registers its card in
-- a chat and gives the model a short id; SendToUser lists the id and the card shows under that
-- message. A table of its own, which the release before never reads.
CREATE TABLE info_card_ids (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    -- Five characters from 0-9A-Z, unique in its chat.
    id TEXT NOT NULL,
    -- The call whose result gave the id: the id lasts the turn that call was in.
    call_id TEXT NOT NULL,
    -- The card as the wire carries it (atlas/api/contracts/info_cards.py), JSON.
    card TEXT NOT NULL,
    registered_at REAL NOT NULL,
    -- The SendToUser call that showed it, and where it stood in that call's list; null until shown.
    shown_by TEXT,
    shown_order INTEGER,
    PRIMARY KEY (session_id, id)
);

CREATE INDEX info_card_ids_shown ON info_card_ids(session_id, shown_by);
