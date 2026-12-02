-- Whether work is the hourly Round's, kept on the work as it is admitted, so it outlives the Round's
-- own session and observations (atlas/store/round_started.py;
-- docs/adr/2026-11-18-the-round-never-reads-money-apps.md). `tasks.round_work`: a root task's work
-- is the Round's and the user hasn't made it theirs. `open_items.round_work`: the item's first
-- writer was the Round's work. `open_items.taken_by_the_user`: the user pressed Try again, Resume
-- or Bring back on its check, or answered work on it. `routines.round_work`: the Round's work set
-- the routine up and the user hasn't edited it. What is still kept of earlier work is marked by
-- 202611181201_round_work_kept.sql.
ALTER TABLE tasks ADD COLUMN round_work INTEGER NOT NULL DEFAULT 0;
ALTER TABLE open_items ADD COLUMN round_work INTEGER NOT NULL DEFAULT 0;
ALTER TABLE open_items ADD COLUMN taken_by_the_user INTEGER NOT NULL DEFAULT 0;
ALTER TABLE routines ADD COLUMN round_work INTEGER NOT NULL DEFAULT 0;
