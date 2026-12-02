-- What is still kept of the Round's work from before its fact was kept on the work
-- (202611181200_round_work.sql), marked as the engine marks it as work is admitted
-- (atlas/store/round_started.py). The user's direction on work (any `task_authority` row, which
-- only their own words write: Atlas's own runs record none) makes it theirs, and the Open item
-- its card belongs to, from that time on. The Round's work is a closure: the Round's runs, the
-- Wake-ups they started on items not the user's then, and down from those, the items each first
-- wrote before the user directed it, those items' checks, the routines each set up before the
-- user directed it, their scheduled runs and work carrying on their cards. A user's Try again,
-- Resume or Bring back and their edit of a routine were never recorded, so they aren't read.
-- What is already gone stays unmarked.
CREATE TEMP TABLE round_work_tree AS
WITH RECURSIVE tree(id, root) AS (
  SELECT id, id FROM tasks WHERE parent_id IS NULL
  UNION ALL
  SELECT t.id, tree.root FROM tasks t JOIN tree ON t.parent_id = tree.id
)
SELECT id, root FROM tree;

CREATE TEMP TABLE round_work_directed AS
SELECT tree.root AS root_id, MIN(a.created_at) AS directed_at
FROM task_authority a
JOIN round_work_tree tree ON tree.id = a.task_id
JOIN tasks t ON t.id = a.task_id
-- A task's first row in its own words is how it began (a routine's run), recorded before it was
-- admitted, not the user's direction (task_directions.user_directions).
WHERE NOT (
  a.instruction = t.instruction
  AND a.id = (SELECT MIN(id) FROM task_authority WHERE task_id = a.task_id)
)
GROUP BY tree.root;

CREATE TEMP TABLE round_work_taken AS
SELECT c.open_item_id AS item_id, MIN(d.directed_at) AS taken_at
FROM execution_cards c JOIN round_work_directed d ON d.root_id = c.task_id
WHERE c.open_item_id IS NOT NULL
GROUP BY c.open_item_id;

-- What started work, and the work it started, with what the engine checked as it did.
CREATE TEMP TABLE round_work_edges (from_kind TEXT, from_id TEXT, to_kind TEXT, to_id TEXT);

-- An item a root task first wrote, before the user directed that task (a run with the Round's
-- trigger is the Round's whatever it was told).
INSERT INTO round_work_edges
SELECT 'task', w.id, 'item', i.id
FROM open_items i
JOIN tasks w ON w.id = i.check_continues_task_id
LEFT JOIN round_work_directed d ON d.root_id = w.id
WHERE i.check_origin = 'atlas_initiated'
  AND (
    w.trigger = 'round' OR d.directed_at IS NULL OR d.directed_at > COALESCE(
      (
        SELECT MIN(h.at) FROM open_item_history h
        JOIN round_work_tree x ON x.id = h.task_id
        WHERE h.item_id = i.id AND x.root = w.id
      ),
      i.created_at
    )
  );

-- A Next check's Wake-up on an item not the user's when it was admitted.
INSERT INTO round_work_edges
SELECT 'item', i.id, 'task', t.id
FROM execution_cards c
JOIN tasks t ON t.id = c.task_id AND t.parent_id IS NULL
JOIN open_items i ON i.id = c.open_item_id
LEFT JOIN round_work_taken k ON k.item_id = i.id
WHERE c.origin_kind = 'check' AND c.routine_id IS NULL
  AND COALESCE(i.check_origin, '') <> 'task_continuation'
  AND (k.taken_at IS NULL OR k.taken_at > t.created_at);

-- A routine a root task set up, before the user directed that task.
INSERT INTO round_work_edges
SELECT 'task', w.id, 'routine', m.id
FROM routines m
JOIN tasks w ON w.id = m.continues_task_id
LEFT JOIN round_work_directed d ON d.root_id = w.id
WHERE m.origin = 'atlas_initiated'
  AND (w.trigger = 'round' OR d.directed_at IS NULL OR d.directed_at > m.created_at);

-- A routine's scheduled run; a Run now is the user's.
INSERT INTO round_work_edges
SELECT 'routine', r.routine_id, 'task', r.task_id
FROM routine_runs r
JOIN execution_cards c ON c.task_id = r.task_id AND c.routine_id = r.routine_id
JOIN tasks t ON t.id = r.task_id AND t.parent_id IS NULL
WHERE r.occurrence NOT LIKE 'manual:%';

-- Work carrying on a card in the card's own session, admitted before the user directed the card.
INSERT INTO round_work_edges
SELECT 'task', f.execution_id, 'task', f.task_id
FROM execution_followups f
JOIN tasks t ON t.id = f.task_id AND t.parent_id IS NULL
JOIN tasks c ON c.id = f.execution_id AND c.session_id = t.session_id
LEFT JOIN round_work_directed d ON d.root_id = c.id
WHERE c.trigger = 'round' OR d.directed_at IS NULL OR d.directed_at > t.created_at;

CREATE TEMP TABLE round_work_marked AS
WITH RECURSIVE marked(kind, id) AS (
  SELECT 'task', id FROM tasks WHERE parent_id IS NULL AND trigger = 'round'
  UNION
  -- A Wake-up the Round or the tidy-up started on an item not the user's when it was admitted.
  SELECT 'task', t.id
  FROM execution_cards c
  JOIN tasks t ON t.id = c.task_id AND t.parent_id IS NULL
  JOIN proactive_observations o ON o.id = c.origin_id
  JOIN open_items i ON i.id = c.open_item_id
  LEFT JOIN round_work_taken k ON k.item_id = i.id
  WHERE c.routine_id IS NULL AND c.origin_kind <> 'check' AND o.source = 'atlas.round'
    AND COALESCE(i.check_origin, '') <> 'task_continuation'
    AND (k.taken_at IS NULL OR k.taken_at > t.created_at)
  UNION
  SELECT e.to_kind, e.to_id
  FROM round_work_edges e JOIN marked m ON m.kind = e.from_kind AND m.id = e.from_id
)
SELECT kind, id FROM marked;

UPDATE tasks SET round_work = 1
WHERE trigger <> 'round'
  AND id IN (SELECT id FROM round_work_marked WHERE kind = 'task')
  AND id NOT IN (SELECT root_id FROM round_work_directed);

UPDATE open_items SET round_work = 1
WHERE id IN (SELECT id FROM round_work_marked WHERE kind = 'item');

UPDATE open_items SET taken_by_the_user = 1
WHERE id IN (SELECT item_id FROM round_work_taken);

UPDATE routines SET round_work = 1
WHERE id IN (SELECT id FROM round_work_marked WHERE kind = 'routine');

DROP TABLE round_work_marked;
DROP TABLE round_work_edges;
DROP TABLE round_work_taken;
DROP TABLE round_work_directed;
DROP TABLE round_work_tree;
