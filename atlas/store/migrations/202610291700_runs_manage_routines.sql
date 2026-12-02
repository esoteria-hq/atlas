-- A routine's run changes its own routine with the `routine` tool, so no run's change waits on a
-- stuck card's Apply any more (.scratch/routines-rework/issues/06-runs-manage-routines.md). A card
-- kept stuck for one is no longer stuck and the work that waited only on it is done: this release
-- has no Apply to carry it on, and the release before still runs with them settled. The table, the
-- 'apply' CHECK value and the proposals themselves stay, as the release before left them.
UPDATE tasks SET status = 'completed', wait_reason = NULL
WHERE status = 'waiting' AND wait_reason = 'blocked'
    AND id IN (SELECT task_id FROM stuck_cards WHERE fix = 'apply');
DELETE FROM stuck_cards WHERE fix = 'apply';
