-- What each run was marked: the user's thumbs on its reply, and the flags its Trace raised as it
-- ended (a model call failed, a tool failed, stopped, corrected, stalled, out of budget). Each
-- goes to Langfuse as a score; `atlas trace list --failed` reads them.
CREATE TABLE run_marks (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL NOT NULL,
    comment TEXT,
    PRIMARY KEY (run_id, name)
);
