-- What the user was shown and picked of Atlas's suggestions (.scratch/personal-suggestions/spec.md,
-- decision 8): one row a suggestion shown in a visit, or picked. The place is where it was shown:
-- a page's subject (place_kind "meeting", "rolodex" or "document", place_id its id), a list page
-- (its kind and title) or a place of its own ("starters", place_id ''). `said` is the label as
-- said (no case, no punctuation), which a suggestion is matched by; `day` is the user's day it
-- happened on, so two visits in one day count once toward ignored.
CREATE TABLE suggestion_events (
    id INTEGER PRIMARY KEY,
    event TEXT NOT NULL CHECK (event IN ('shown', 'picked')),
    place_kind TEXT NOT NULL,
    place_id TEXT NOT NULL,
    label TEXT NOT NULL,
    said TEXT NOT NULL,
    -- A pick's whole ask and how it was made; NULL for a suggestion shown.
    ask TEXT,
    how TEXT CHECK (how IN ('click', 'voice')),
    day TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX suggestion_events_by_place ON suggestion_events (place_kind, place_id, said);
CREATE INDEX suggestion_events_by_age ON suggestion_events (at);
