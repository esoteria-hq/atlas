-- Atlas's own work a provider outage paused on the user (`provider-exhausted`, its fast tries used
-- up) waits the outage out like work paused from now on (`task_progress.defer`): due at once, its
-- first failure forgotten, so it starts a fresh day of tries. A chat or Compose stays with its
-- user. Live 2026-11-07 eleven cards stayed paused after DeepSeek came back. The release before
-- reads `provider` waits and task_retries' three columns as they are.
INSERT INTO task_retries(task_id, attempts, next_at)
SELECT id, 0, 0 FROM tasks
WHERE status = 'waiting' AND wait_reason = 'provider-exhausted' AND stop_requested = 0
  AND trigger NOT IN ('chat', 'compose')
ON CONFLICT(task_id) DO UPDATE SET attempts = 0, next_at = 0;

DELETE FROM task_retry_starts WHERE task_id IN (
  SELECT id FROM tasks
  WHERE status = 'waiting' AND wait_reason = 'provider-exhausted' AND stop_requested = 0
    AND trigger NOT IN ('chat', 'compose')
);

UPDATE tasks SET wait_reason = 'provider'
WHERE status = 'waiting' AND wait_reason = 'provider-exhausted' AND stop_requested = 0
  AND trigger NOT IN ('chat', 'compose');
