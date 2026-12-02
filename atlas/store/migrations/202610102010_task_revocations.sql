CREATE TABLE task_revocations (task_id TEXT NOT NULL, epoch INTEGER NOT NULL, session_id TEXT NOT NULL, trigger TEXT NOT NULL, PRIMARY KEY(task_id,epoch));
