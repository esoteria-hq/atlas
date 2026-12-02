-- A login card (atlas/store/login_cards.py): the Atlas card a background run leaves on Approvals
-- when a site's sign-in ran out, one for each routine and site while it is open. The row ties the
-- card's own sign-in work (its task) to the routine whose run left it ('atlas' for Atlas's own
-- work), the site's origin and the sign-in page's address.
CREATE TABLE login_cards (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    routine TEXT NOT NULL,
    origin TEXT NOT NULL,
    address TEXT NOT NULL,
    left_at REAL NOT NULL
);
CREATE INDEX login_cards_by_site ON login_cards(routine, origin, left_at);
