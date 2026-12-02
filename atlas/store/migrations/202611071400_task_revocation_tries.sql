-- How many times an owed cloud Stop failed and when it may be tried next (atlas/api/task_cleanup.py),
-- beside task_revocations rather than in it: the release before inserts into that table by position.
-- Each row goes with its owed Stop.
CREATE TABLE task_revocation_tries (
  task_id TEXT NOT NULL,
  epoch INTEGER NOT NULL,
  tries INTEGER NOT NULL,
  retry_at REAL NOT NULL,
  PRIMARY KEY(task_id, epoch),
  FOREIGN KEY(task_id, epoch) REFERENCES task_revocations(task_id, epoch) ON DELETE CASCADE
);
