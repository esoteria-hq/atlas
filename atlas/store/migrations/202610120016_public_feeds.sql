-- Feed identities and conditional validators belong only to this Profile.
CREATE TABLE public_feeds (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    observed_at TEXT,
    etag TEXT,
    last_modified TEXT,
    snapshot TEXT
);
