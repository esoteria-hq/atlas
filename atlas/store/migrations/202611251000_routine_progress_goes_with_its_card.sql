-- A routine run's progress goes with its card, which goes with its task, so the run can be
-- deleted (its 30 days of finished work up, or the user's Delete). A row whose card is already
-- gone is not carried over.
CREATE TABLE routine_progress_new (
 task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
 progress_json TEXT NOT NULL DEFAULT '{}',
 quiet INTEGER NOT NULL DEFAULT 0,
 observation TEXT
);
INSERT INTO routine_progress_new(task_id,progress_json,quiet,observation)
 SELECT task_id,progress_json,quiet,observation FROM routine_progress
 WHERE task_id IN (SELECT task_id FROM execution_cards);
DROP TABLE routine_progress;
ALTER TABLE routine_progress_new RENAME TO routine_progress;
