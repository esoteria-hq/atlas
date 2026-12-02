-- A run that ended waiting keeps no Run outcome once its task's work went on in a later run
-- (GLOSSARY: Run outcome), as `runs.begin` now keeps it: before, each such run read "still
-- waiting" for good, so an hour of the model out of credit left a run a minute per profile reading
-- "still waiting: model" though its task went on (ESO-575, 2026-11-27). A task's newest run keeps
-- its outcome, so work really still held still reads as waiting. Each task's runs are ranked once,
-- newest first, so a task with thousands of runs costs no more than its share of the table.
UPDATE runs SET outcome = NULL, outcome_reason = NULL
WHERE outcome = 'waiting'
  AND rowid IN (
    SELECT rowid FROM (
      SELECT rowid, ROW_NUMBER() OVER (
        PARTITION BY task_id ORDER BY started_at DESC, rowid DESC
      ) AS newest
      FROM runs
      WHERE task_id IS NOT NULL
    )
    WHERE newest > 1
  );
