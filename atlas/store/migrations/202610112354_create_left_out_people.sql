-- People the rep left out: Atlas drafts nothing to them and never keeps them on a prospect list.
-- A stand-in until the Rolodex (branch per_4) is merged: there it is the people table's
-- left_out, and this table's rows move there. Times are Unix seconds (REAL).

CREATE TABLE left_out_people (
    id INTEGER PRIMARY KEY,
    -- Lowercase; empty when only the name and company are known.
    email TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    left_out_at REAL NOT NULL
);
