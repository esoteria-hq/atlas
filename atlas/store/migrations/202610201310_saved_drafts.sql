-- Each email draft Atlas saved in the rep's mail, so What Atlas did can list it.
CREATE TABLE saved_drafts (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    account TEXT NOT NULL,
    recipients TEXT NOT NULL,
    subject TEXT NOT NULL,
    at REAL NOT NULL
);
