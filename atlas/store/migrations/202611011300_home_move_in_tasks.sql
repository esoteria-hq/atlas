-- The tasks whose old folders the cloud computer moved, as its answer to the move list named them
-- (a JSON list of task ids): only such a task's `work/…` is where the move put it, which only the
-- cloud computer's file routes find (`home_moves.may_have_moved`).
ALTER TABLE home_move_ins ADD COLUMN moved_tasks TEXT NOT NULL DEFAULT '[]';
