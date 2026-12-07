-- A traced model call records whether it was its run's own (the loop's, not a side call made beside
-- it) and whether the user's correction cut it short; the marks a run gets as it ends read both.
ALTER TABLE trace_calls ADD COLUMN runs_own INTEGER NOT NULL DEFAULT 0;
ALTER TABLE trace_calls ADD COLUMN redirected INTEGER NOT NULL DEFAULT 0;

-- A run still going is flagged when the engine next starts: its calls traced before this release
-- are its own when their prompt cache was its session's.
UPDATE trace_calls SET runs_own = 1
WHERE runs_own = 0
    AND EXISTS (
        SELECT 1 FROM runs
        WHERE runs.id = trace_calls.run_id
            AND runs.ending IS NULL
            AND ':' || runs.session_id = substr(
                coalesce(
                    json_extract(trace_calls.request, '$.prompt_cache_key'),
                    json_extract(trace_calls.request, '$.scope')
                ),
                -length(runs.session_id) - 1
            )
    );
