-- A research the rep approved on a `credits.spend` card, carried out in Clay in runs of up to 100
-- companies (.scratch/campaign-connectors/spec.md, Tools: prospects_research). Each run's Clay id
-- is kept as soon as Clay gives it, so an engine started again carries on checking the runs
-- already started instead of starting them again. Times are Unix seconds (REAL).

CREATE TABLE researches (
    approval_id TEXT PRIMARY KEY REFERENCES approvals (id) ON DELETE CASCADE,
    list_id TEXT NOT NULL,
    question TEXT NOT NULL,
    -- The rep's research function in Clay, as the connection held it when the research began.
    function_id TEXT NOT NULL,
    -- The rep's Clay credits before the first run; NULL when Clay didn't say.
    balance_before REAL,
    started_at REAL NOT NULL
);

CREATE TABLE research_runs (
    approval_id TEXT NOT NULL REFERENCES researches (approval_id) ON DELETE CASCADE,
    -- Its place among the research's runs, from 1.
    part INTEGER NOT NULL,
    -- The companies it researches, as JSON: [{"item", "name", "domain", "rows": [n, ...]}].
    companies TEXT NOT NULL,
    -- waiting: not started; starting: asked Clay to start it, no answer yet; running: Clay gave
    -- its id; done: its results are on the rows; refused: Clay refused to start it; unknown: a
    -- start whose answer was lost, or a run Atlas stopped checking; not_run: never started.
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'starting', 'running', 'done', 'refused', 'unknown',
                          'not_run')),
    run_id TEXT,
    started_at REAL,
    -- Once done: how many of its companies were answered, and how many Clay couldn't research.
    answered INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    -- Clay's words for a refused start or a failed company, or why it is unknown.
    problem TEXT,
    PRIMARY KEY (approval_id, part)
);
