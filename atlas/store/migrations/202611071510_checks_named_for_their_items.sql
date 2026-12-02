-- A card an Open item's check made before checks were named for their items (2026-11-01) is
-- still headed "Follow unfinished outcome", which says nothing (live 2026-11-07: 570 cards on one
-- profile). Each takes its item's words as `open_item_scope.check_name` gives a check now: the
-- words without their closing full stop, and past 80 characters, cut between words at 79 with
-- "…". A card with no item keeps its heading.
WITH RECURSIVE
named(task_id, words) AS (
  SELECT c.task_id, rtrim(trim(i.text), '.')
  FROM execution_cards c JOIN open_items i ON i.id = c.open_item_id
  WHERE c.title = 'Follow unfinished outcome' AND trim(i.text) != ''
),
-- The first 79 characters, a letter at a time shorter until they end at a space.
cut(task_id, head) AS (
  SELECT task_id, substr(words, 1, 79) FROM named
  WHERE length(words) > 80 AND instr(substr(words, 1, 79), ' ') > 0
  UNION ALL
  SELECT task_id, substr(head, 1, length(head) - 1) FROM cut WHERE substr(head, -1) != ' '
),
titles(task_id, title) AS (
  SELECT task_id, words FROM named WHERE length(words) <= 80
  UNION ALL
  SELECT task_id, rtrim(head, ' ,;:') || '…' FROM cut WHERE substr(head, -1) = ' '
  UNION ALL
  SELECT task_id, substr(words, 1, 79) || '…' FROM named
  WHERE length(words) > 80 AND instr(substr(words, 1, 79), ' ') = 0
)
UPDATE execution_cards
SET title = (SELECT title FROM titles WHERE titles.task_id = execution_cards.task_id)
WHERE task_id IN (SELECT task_id FROM titles);
