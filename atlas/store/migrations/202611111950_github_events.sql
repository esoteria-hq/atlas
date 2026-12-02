-- GitHub telling Atlas of its changes (atlas/store/github_events.py): the route behind the GitHub
-- App's one webhook that the server's route broker gave each GitHub connection, with the App's
-- installations the user's sign-in reaches; and each signed delivery kept, for the picked
-- Repositories only, with the news it brings the run of the coding job whose pull request it is
-- on (none for any other pull request: kept for routines to bind).
CREATE TABLE github_event_routes (
    connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
    route TEXT NOT NULL UNIQUE,
    -- The installation ids the route broker confirmed, a JSON list of strings.
    installations TEXT NOT NULL,
    user_id TEXT NOT NULL,
    routed_at REAL NOT NULL
);

CREATE TABLE github_event_receipts (
    id TEXT PRIMARY KEY,
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    delivery_id TEXT NOT NULL UNIQUE,
    event TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT '',
    repository_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    pull_request INTEGER,
    head_sha TEXT,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    -- The coding job whose pull request it is on, and what its run is told of it.
    job_id TEXT,
    news TEXT,
    -- The task whose run is told: the job's own, or a later turn of its chat woken to hear it.
    tell_task_id TEXT,
    told INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX github_event_receipts_untold ON github_event_receipts(told, job_id)
    WHERE news IS NOT NULL;
CREATE INDEX github_event_receipts_by_pull_request
    ON github_event_receipts(repository_id, pull_request);
