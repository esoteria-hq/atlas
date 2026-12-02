-- A Stop still owed to a coding job on the user's Mac whose task has been deleted, its row in
-- coding_jobs with it (a deleted chat): the job may still run there. Sent by the upkeep pass until
-- that Mac ends the job or has no such job, or the job's time limit passes
-- (atlas/store/owed_mac_coding_stops.py, .scratch/coding-agents/issues/21-mac-safety.md).
CREATE TABLE owed_mac_coding_stops (
    job_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    give_up_at REAL NOT NULL
);
