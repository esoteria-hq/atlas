-- A recorded tool result keeps the control effect needed to Rerun it faithfully.
ALTER TABLE trace_tool_calls ADD COLUMN ends_run INTEGER NOT NULL DEFAULT 0;
-- Experiment traces carry rep data too; their source keeps deletions and expiry complete.
CREATE TABLE trace_experiments (
    trace_id TEXT PRIMARY KEY,
    source_run_id TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX trace_experiments_by_source ON trace_experiments(source_run_id);
