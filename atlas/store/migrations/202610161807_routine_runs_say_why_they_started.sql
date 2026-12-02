-- Why each routine run started (it was due, a source it watches changed, the user pressed Run now,
-- the end-of-day check) and the change that started it, kept from admission so the run's first
-- message is built once, when it starts (`scheduler.first_message`, `built_at`). The routine's
-- accepted requirements and inherited limits leave the run's task authority, where they read as
-- the user's words: the routine block and `inherited_scope` carry them
-- (.scratch/instructions-rewrite/issues/07-routines.md).
CREATE TABLE routine_run_starts (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 because TEXT NOT NULL,
 what_changed TEXT,
 built_at REAL
);

DELETE FROM task_authority
WHERE instruction LIKE 'Accepted dependencies and limits: %'
   OR instruction LIKE 'Inherited scope boundary; %';
