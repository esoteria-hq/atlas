-- People the user said to forget from the Rolodex (atlas/store/rolodex_forgotten.py): the names
-- and handles their page had, so the list of people to read leaves them out and Atlas makes them
-- no page again until the user's own word brings them back.
CREATE TABLE rolodex_forgotten (
    id INTEGER PRIMARY KEY,
    -- JSON lists: the page's name and other names as written, and its handles as
    -- rolodex_top_block.normal_handle compares them (an address alone for a forgotten address).
    names TEXT NOT NULL DEFAULT '[]',
    handles TEXT NOT NULL DEFAULT '[]',
    forgotten_at REAL NOT NULL
);
