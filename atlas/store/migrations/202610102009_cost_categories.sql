ALTER TABLE call_allowances ADD COLUMN kind TEXT NOT NULL DEFAULT 'model';
CREATE TABLE computer_cost_checkpoint(machine_id TEXT PRIMARY KEY, seconds REAL NOT NULL, observed_at REAL NOT NULL);
CREATE TABLE computer_admissions(key TEXT PRIMARY KEY, task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
 reservation_id TEXT NOT NULL REFERENCES call_allowances(id), expires_at REAL NOT NULL, used_at REAL NOT NULL);
