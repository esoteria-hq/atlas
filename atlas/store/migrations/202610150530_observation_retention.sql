-- Observation upkeep reads only the rows it can change: pending ones, ones still holding source
-- context, ones old enough to prune, and a task's own.
ALTER TABLE proactive_observations ADD COLUMN context_kept INTEGER NOT NULL DEFAULT 1 CHECK (context_kept IN (0,1));
UPDATE proactive_observations SET context_kept=0
 WHERE json_extract(context_json,'$.context_expired') IS NOT NULL;
CREATE INDEX proactive_observations_pending ON proactive_observations(connection_id,received_at,id)
 WHERE admitted=0;
CREATE INDEX proactive_observations_kept ON proactive_observations(received_at)
 WHERE admitted=1 AND context_kept=1;
CREATE INDEX proactive_observations_admitted ON proactive_observations(received_at)
 WHERE admitted=1;
CREATE INDEX proactive_observations_task ON proactive_observations(task_id);
