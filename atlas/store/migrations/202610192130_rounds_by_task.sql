-- A round is found by its task (`rounds.at_work` on every upkeep pass, `rounds.of_task`,
-- `rounds.note`).
CREATE INDEX rounds_by_task ON rounds (task_id);
