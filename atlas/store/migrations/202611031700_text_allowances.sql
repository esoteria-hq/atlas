-- Which texts from the user's Mac go with no card, Grok Bot's way: the allowed recipients, each
-- added by Always allow on a text card once that text went and kept until the user removes them
-- in Settings, and the user's Send texts without asking switch (off until they turn it on).
-- Auto Review still checks each text that goes with no card.
CREATE TABLE allowed_recipients (
    -- The person's phone number or email, as the text card's one-to-one sends to them.
    handle TEXT PRIMARY KEY,
    -- Their name, as the card named the conversation.
    name TEXT NOT NULL,
    -- The text card whose Always allow added them.
    card_id TEXT,
    allowed_at REAL NOT NULL
);

-- Always allow pressed on a text card: the person it carries, kept until that text settles, then
-- added to the allowed recipients ("added") or dropped ("not_sent").
CREATE TABLE allowed_recipient_choices (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    handle TEXT NOT NULL,
    name TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('on_send', 'added', 'not_sent')),
    chosen_at REAL NOT NULL
);

-- The one row of the Send texts without asking switch; no row means off.
CREATE TABLE text_sends_without_asking (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    turned_on_at REAL NOT NULL
);
