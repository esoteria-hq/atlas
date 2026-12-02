-- Each tool call of a run as its Trace keeps it: what went in, the result exactly as the model was
-- sent it (scrubbed of secrets), whether it worked, and when it ran. A call a stop or a guardrail
-- kept from running has the same start and end.
CREATE TABLE trace_tool_calls (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    name TEXT NOT NULL,
    arguments TEXT NOT NULL,
    output TEXT NOT NULL,
    ok INTEGER NOT NULL,
    -- The tool said it worked, but its result says it failed (an error inside it).
    failed_in_its_result INTEGER NOT NULL,
    summary TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    PRIMARY KEY (run_id, call_id)
);
