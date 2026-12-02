-- Work the cloud computer time running out relabelled from waiting on its card to the budget wait
-- goes back to what its cards say, as the fence leaves it from now on (`waits.SET_ASIDE`): waiting
-- on a card still pending or sending (or one Atlas is still checking on, `checked_tries.checking`);
-- once every card was decided while it sat paused, carried on as the decision would have
-- (`action_reviews.settle`): on the user's word about a card whose outcome is unknown, else ready.
-- Its engine-made "used up the cloud computer time" stuck card leaves with the pause. Live
-- 2026-11-10: four email cards' work sat paused while each card waited for Send. Budget work whose
-- cards were all decided before it paused paused on its own and stays so. The release before
-- reads these waits as they are. Work made ready records no notice: `notifications.record`, which
-- the decision's own path calls, tells nothing for ready work.
CREATE TEMP TABLE card_work_back AS
SELECT
    t.id AS task_id,
    CASE
        WHEN EXISTS (
            SELECT 1 FROM action_reviews r JOIN approvals a ON a.id = r.card_id
            WHERE r.task_id = t.id AND (
                a.status IN ('pending', 'sending')
                OR (a.status = 'unknown' AND EXISTS (
                    SELECT 1 FROM checked_tries c WHERE c.card_id = a.id AND c.asks_user = 0
                ))
            )
        ) THEN 'approval'
        WHEN EXISTS (
            SELECT 1 FROM action_reviews r JOIN approvals a ON a.id = r.card_id
            WHERE r.task_id = t.id AND a.status = 'unknown'
        ) THEN 'reconciliation'
    END AS wait
FROM tasks t
WHERE t.status = 'waiting' AND t.wait_reason = 'budget' AND t.stop_requested = 0
  AND EXISTS (
    SELECT 1 FROM action_reviews r JOIN approvals a ON a.id = r.card_id
    WHERE r.task_id = t.id AND (a.status IN ('pending', 'sending') OR a.decided_at >= t.updated_at)
  );

DELETE FROM stuck_cards
WHERE said = 0
  AND reason = 'This work used up the cloud computer time it was given, so it paused.'
  AND stuck_task_id IN (SELECT task_id FROM card_work_back);

UPDATE tasks SET wait_reason = (SELECT wait FROM card_work_back WHERE task_id = tasks.id)
WHERE id IN (SELECT task_id FROM card_work_back WHERE wait IS NOT NULL)
  AND status = 'waiting' AND wait_reason = 'budget';

UPDATE tasks
SET status = 'ready', wait_reason = NULL, owner = NULL, lease_until = 0,
    updated_at = (julianday('now') - 2440587.5) * 86400.0
WHERE id IN (SELECT task_id FROM card_work_back WHERE wait IS NULL)
  AND status = 'waiting' AND wait_reason = 'budget';

DROP TABLE card_work_back;
