-- Record the routine that launched a Teammate-delegated Atlas Code turn so completion wakes
-- carry routine provenance and deliver a concise routine digest.
ALTER TABLE teammate_code_runs ADD COLUMN routine_id TEXT REFERENCES routines(id) ON DELETE SET NULL;
ALTER TABLE teammate_code_runs ADD COLUMN routine_name TEXT;
