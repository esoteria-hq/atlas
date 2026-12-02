-- What a Rolodex reading spent, kept on its row once its task goes with Atlas's finished work
-- (`finished_work.outlive`), so the first fill's limit "in all" never starts again
-- (`rolodex_readings.spent`). Rows whose task already went lost theirs before this.
ALTER TABLE rolodex_readings ADD COLUMN spent_usd REAL CHECK (spent_usd IS NULL OR spent_usd >= 0);
