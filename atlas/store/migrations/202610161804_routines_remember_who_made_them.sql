-- Who made each routine: the user (they saved or accepted it, `routine`), or Atlas, to finish a
-- task the user asked for (`task_continuation`, continuing that task) or as its own follow-up
-- (`atlas_initiated`, continuing the wake-up or check it came from). A run's authority follows
-- it (.scratch/instructions-rewrite/issues/04-authority-contract.md).
ALTER TABLE routines ADD COLUMN origin TEXT NOT NULL DEFAULT 'routine'
  CHECK (origin IN ('routine','task_continuation','atlas_initiated'));
ALTER TABLE routines ADD COLUMN continues_task_id TEXT;

-- Atlas made every routine with an automation row: it continues the root task of its first origin.
UPDATE routines SET
  continues_task_id = (
    SELECT o.owner_task_id FROM routine_origins o WHERE o.routine_id = routines.id
    ORDER BY o.created_at, o.creator_task_id LIMIT 1
  ),
  origin = (
    SELECT CASE
      WHEN c.origin_kind IN ('event','connection','follow') THEN 'atlas_initiated'
      WHEN c.origin_kind IN ('rep','routine','check') THEN 'task_continuation'
      WHEN EXISTS (SELECT 1 FROM execution_followups f WHERE f.task_id = o.owner_task_id)
        THEN 'task_continuation'
      WHEN t.id IS NOT NULL AND t.trigger IN ('chat','compose') THEN 'task_continuation'
      WHEN t.id IS NULL AND o.trigger IN ('chat','compose') THEN 'task_continuation'
      ELSE 'atlas_initiated'
    END
    FROM routine_origins o
    LEFT JOIN tasks t ON t.id = o.owner_task_id
    LEFT JOIN execution_cards c ON c.task_id = o.owner_task_id
    WHERE o.routine_id = routines.id
    ORDER BY o.created_at, o.creator_task_id LIMIT 1
  )
WHERE id IN (SELECT routine_id FROM routine_automation)
  AND EXISTS (SELECT 1 FROM routine_origins o WHERE o.routine_id = routines.id);

-- One continuing a run of another routine takes that routine's origin: Atlas's own follow-up stays
-- Atlas's, and a check finishing a user's task continues that task. Chains are short (a routine's
-- origins are acyclic), so a few passes reach each one's start.
UPDATE routines SET origin = 'atlas_initiated'
WHERE origin = 'task_continuation' AND EXISTS (
  SELECT 1 FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'atlas_initiated' AND r.id <> routines.id
);
UPDATE routines SET continues_task_id = (
  SELECT r.continues_task_id FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'task_continuation' AND r.id <> routines.id
)
WHERE origin = 'task_continuation' AND EXISTS (
  SELECT 1 FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'task_continuation' AND r.id <> routines.id
);
UPDATE routines SET origin = 'atlas_initiated'
WHERE origin = 'task_continuation' AND EXISTS (
  SELECT 1 FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'atlas_initiated' AND r.id <> routines.id
);
UPDATE routines SET continues_task_id = (
  SELECT r.continues_task_id FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'task_continuation' AND r.id <> routines.id
)
WHERE origin = 'task_continuation' AND EXISTS (
  SELECT 1 FROM execution_cards c JOIN routines r ON r.id = c.routine_id
  WHERE c.task_id = routines.continues_task_id AND c.origin_kind IN ('routine','check')
    AND r.origin = 'task_continuation' AND r.id <> routines.id
);
