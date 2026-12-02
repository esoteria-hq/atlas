-- Each request the desktop sent under a request key, accepted once: its method, a sha256 of the
-- method and its params (never the params, which can hold a pasted secret), and how it ended, so
-- the same key sent again (after a dropped connection, a second press, a restart) runs nothing
-- (atlas/store/answered_requests.py). An accepted request with no outcome was cut off by a
-- restart: its outcome is unknown.
CREATE TABLE answered_requests (
    request_key TEXT PRIMARY KEY,
    method TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    outcome TEXT CHECK (outcome IN ('done', 'refused')),
    accepted_at REAL NOT NULL
);
CREATE INDEX answered_requests_by_time ON answered_requests (accepted_at);
