-- The run that stopped its own routine (an Open item it closed, `open_item_routines.stop_for`):
-- written with the Stop, so that run alone goes on once given back ready while the Stop still
-- holds every other ready run of the routine (`routines.blocked`).
CREATE TABLE routine_stopped_by_its_run (
 routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
 task_id TEXT NOT NULL
);
