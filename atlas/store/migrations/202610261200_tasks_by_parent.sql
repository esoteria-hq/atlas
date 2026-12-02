-- Each task's helpers, by its id: a card's family of tasks (execution_cards._FAMILY) walks down
-- from its work through them, and without this SQLite built a throwaway index over every task at
-- each step (live 2026-10-26: ~5 ms a card over 4,100 tasks, 1.5 s of each card list).
CREATE INDEX tasks_parent ON tasks(parent_id);
