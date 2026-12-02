-- Each Rolodex reading's check: the run that checks the reading's held copy against its sources
-- before it lands (`api.rolodex_checks`), and what it spent, kept on the reading's row once its
-- task goes with Atlas's finished work (`finished_work.outlive`), so the reading's limit counts it
-- (`rolodex_readings.spent`).
ALTER TABLE rolodex_readings ADD COLUMN check_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL;
ALTER TABLE rolodex_readings ADD COLUMN check_spent_usd REAL
    CHECK (check_spent_usd IS NULL OR check_spent_usd >= 0);
