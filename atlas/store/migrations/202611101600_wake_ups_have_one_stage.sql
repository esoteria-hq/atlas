-- A Wake-up's stage before its work, one declared column (`proactive_lifecycles.WAKE_UPS`;
-- .scratch/state-machines/issues/16-wake-ups-and-waits.md) in place of five that encoded it:
-- `admitted`, `task_id`, `closed_reason`, `waiting_reason` with `waiting_since`, and
-- `held_owners`. The five stay, written with every move (`observations`), because the release
-- before reads them; a later release drops what no kept release reads (CODING_STANDARDS.md,
-- migrations). A row nothing says otherwise of is admitted, as `admitted` defaults to 1.
ALTER TABLE proactive_observations ADD COLUMN stage TEXT NOT NULL DEFAULT 'admitted'
    CHECK (stage IN ('pending', 'waiting', 'held', 'admitted', 'cancelled'));

-- Each row's stage, read off its five columns. A row that started work and was then stamped with
-- a reason it never became work (a cancel that reached it, which no longer can) started work.
UPDATE proactive_observations SET stage = CASE
    WHEN admitted = 1 AND task_id IS NULL AND closed_reason IS NOT NULL THEN 'cancelled'
    WHEN admitted = 1 THEN 'admitted'
    WHEN held_owners IS NOT NULL THEN 'held'
    WHEN waiting_reason IS NOT NULL THEN 'waiting'
    ELSE 'pending'
END;

-- Upkeep and admission read only the rows they can change, by stage as they did by `admitted`
-- (202610150530_observation_retention.sql, whose indexes the release before still reads). Each
-- list is spelt as `WAKE_UPS.sql` spells its group, so SQLite matches the queries to them. The
-- narrower index is made last, which is the one SQLite then picks where both serve
-- (`observations.forget_context`'s upkeep; tests/store/test_observation_retention.py).
CREATE INDEX proactive_observations_unadmitted ON proactive_observations(connection_id,received_at,id)
 WHERE stage IN ('pending','waiting','held');
CREATE INDEX proactive_observations_handled ON proactive_observations(received_at)
 WHERE stage IN ('admitted','cancelled');
CREATE INDEX proactive_observations_handled_kept ON proactive_observations(received_at)
 WHERE stage IN ('admitted','cancelled') AND context_kept=1;

-- Rolled back, the release before writes the five columns alone, and keeps a change it inserts
-- unadmitted: the stage follows them, so the release after neither starts a Wake-up again nor
-- loses one that waits. A write that moves the stage itself is left as it is; a task deleted
-- (`task_id` set to NULL) changes no stage.
CREATE TRIGGER wake_up_stage_kept AFTER INSERT ON proactive_observations
WHEN NEW.stage IS NOT CASE
    WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
        THEN 'cancelled'
    WHEN NEW.admitted = 1 THEN 'admitted'
    WHEN NEW.held_owners IS NOT NULL THEN 'held'
    WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
    ELSE 'pending'
END BEGIN
 UPDATE proactive_observations SET stage = CASE
     WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
         THEN 'cancelled'
     WHEN NEW.admitted = 1 THEN 'admitted'
     WHEN NEW.held_owners IS NOT NULL THEN 'held'
     WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
     ELSE 'pending'
 END WHERE id = NEW.id;
END;

CREATE TRIGGER wake_up_stage_followed
AFTER UPDATE OF admitted, closed_reason, waiting_reason, held_owners ON proactive_observations
WHEN NEW.stage IS OLD.stage AND NEW.stage IS NOT CASE
    WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
        THEN 'cancelled'
    WHEN NEW.admitted = 1 THEN 'admitted'
    WHEN NEW.held_owners IS NOT NULL THEN 'held'
    WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
    ELSE 'pending'
END BEGIN
 UPDATE proactive_observations SET stage = CASE
     WHEN NEW.admitted = 1 AND NEW.task_id IS NULL AND NEW.closed_reason IS NOT NULL
         THEN 'cancelled'
     WHEN NEW.admitted = 1 THEN 'admitted'
     WHEN NEW.held_owners IS NOT NULL THEN 'held'
     WHEN NEW.waiting_reason IS NOT NULL THEN 'waiting'
     ELSE 'pending'
 END WHERE id = NEW.id;
END;
