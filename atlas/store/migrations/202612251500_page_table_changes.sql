-- How many times the rows Atlas's pages show changed in each of these tables. A page's stamp
-- (`api/page_stamps.py`) reads a table again only once its number moved. A trigger here may count a
-- change no page shows, never miss one a page does: `_COUNTED` there names the tables each stamp
-- rests on. A migration that rebuilds a table below creates its triggers again.
CREATE TABLE page_table_changes (
    name TEXT PRIMARY KEY,
    changes INTEGER NOT NULL
) WITHOUT ROWID;

INSERT INTO page_table_changes VALUES
    ('execution_cards', 0),
    ('execution_followups', 0),
    ('routine_runs', 0),
    ('approvals', 0),
    ('financial_cards', 0),
    ('tasks', 0),
    ('task_steps', 0),
    ('task_todos', 0),
    ('sessions', 0);

CREATE TRIGGER page_execution_cards_insert AFTER INSERT ON execution_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_cards';
END;

CREATE TRIGGER page_execution_cards_update AFTER UPDATE ON execution_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_cards';
END;

CREATE TRIGGER page_execution_cards_delete AFTER DELETE ON execution_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_cards';
END;

CREATE TRIGGER page_execution_followups_insert AFTER INSERT ON execution_followups
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_followups';
END;

CREATE TRIGGER page_execution_followups_update AFTER UPDATE ON execution_followups
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_followups';
END;

CREATE TRIGGER page_execution_followups_delete AFTER DELETE ON execution_followups
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'execution_followups';
END;

CREATE TRIGGER page_routine_runs_insert AFTER INSERT ON routine_runs
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'routine_runs';
END;

CREATE TRIGGER page_routine_runs_update AFTER UPDATE ON routine_runs
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'routine_runs';
END;

CREATE TRIGGER page_routine_runs_delete AFTER DELETE ON routine_runs
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'routine_runs';
END;

CREATE TRIGGER page_approvals_insert AFTER INSERT ON approvals
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'approvals';
END;

CREATE TRIGGER page_approvals_update AFTER UPDATE ON approvals
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'approvals';
END;

CREATE TRIGGER page_approvals_delete AFTER DELETE ON approvals
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'approvals';
END;

CREATE TRIGGER page_financial_cards_insert AFTER INSERT ON financial_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'financial_cards';
END;

CREATE TRIGGER page_financial_cards_update AFTER UPDATE
    OF card_key, card_id, kind, outcome_id, eligible, suppressed, state,
    revision, assessed_revision, seed, session_id, assessment, error, updated_at
ON financial_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'financial_cards';
END;

CREATE TRIGGER page_financial_cards_delete AFTER DELETE ON financial_cards
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'financial_cards';
END;

-- A chat's own task changes at every step of a turn, and no page these stamps are for shows it
-- unless it has a card, answers one, or is a routine's run. A child task may descend from one.

CREATE TRIGGER page_tasks_insert AFTER INSERT ON tasks
WHEN NEW.parent_id IS NOT NULL
    OR EXISTS (SELECT 1 FROM execution_cards WHERE task_id = NEW.id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = NEW.id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = NEW.id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'tasks';
END;

-- `OR REPLACE` takes the row it replaces away without its delete trigger, and what tied that row to
-- a page is gone by the time the insert's own trigger looks.
CREATE TRIGGER page_tasks_replaced_by_insert BEFORE INSERT ON tasks
WHEN EXISTS (SELECT 1 FROM tasks WHERE id = NEW.id)
    OR EXISTS (SELECT 1 FROM tasks WHERE delegation_key = NEW.delegation_key)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'tasks';
END;

CREATE TRIGGER page_tasks_replaced_by_update BEFORE UPDATE OF id, delegation_key ON tasks
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'tasks';
END;

CREATE TRIGGER page_tasks_update AFTER UPDATE
    OF id, session_id, parent_id, status, wait_reason, result, stop_requested,
    iterations, spent_usd, updated_at, superseded, paused_by_routine, description, subagent_type,
    trigger, toolset
ON tasks
WHEN OLD.parent_id IS NOT NULL OR NEW.parent_id IS NOT NULL
    OR EXISTS (SELECT 1 FROM execution_cards WHERE task_id IN (OLD.id, NEW.id))
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id IN (OLD.id, NEW.id))
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id IN (OLD.id, NEW.id))
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'tasks';
END;

CREATE TRIGGER page_tasks_delete AFTER DELETE ON tasks
WHEN OLD.parent_id IS NOT NULL
    OR EXISTS (SELECT 1 FROM execution_cards WHERE task_id = OLD.id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = OLD.id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = OLD.id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'tasks';
END;

CREATE TRIGGER page_task_steps_insert AFTER INSERT ON task_steps
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id = NEW.task_id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = NEW.task_id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = NEW.task_id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_steps';
END;

CREATE TRIGGER page_task_steps_update AFTER UPDATE
    OF task_id, call_id, name, arguments, status
ON task_steps
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id IN (OLD.task_id, NEW.task_id))
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id IN (OLD.task_id, NEW.task_id))
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id IN (OLD.task_id, NEW.task_id))
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_steps';
END;

CREATE TRIGGER page_task_steps_delete AFTER DELETE ON task_steps
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id = OLD.task_id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = OLD.task_id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = OLD.task_id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_steps';
END;

CREATE TRIGGER page_task_todos_insert AFTER INSERT ON task_todos
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id = NEW.task_id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = NEW.task_id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = NEW.task_id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_todos';
END;

CREATE TRIGGER page_task_todos_update AFTER UPDATE
    OF task_id, revision, items_json
ON task_todos
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id IN (OLD.task_id, NEW.task_id))
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id IN (OLD.task_id, NEW.task_id))
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id IN (OLD.task_id, NEW.task_id))
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_todos';
END;

CREATE TRIGGER page_task_todos_delete AFTER DELETE ON task_todos
WHEN EXISTS (SELECT 1 FROM execution_cards WHERE task_id = OLD.task_id)
    OR EXISTS (SELECT 1 FROM execution_followups WHERE task_id = OLD.task_id)
    OR EXISTS (SELECT 1 FROM routine_runs WHERE task_id = OLD.task_id)
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'task_todos';
END;

CREATE TRIGGER page_sessions_insert AFTER INSERT ON sessions
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'sessions';
END;

CREATE TRIGGER page_sessions_update AFTER UPDATE
    OF id, area, source, title
ON sessions
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'sessions';
END;

CREATE TRIGGER page_sessions_delete AFTER DELETE ON sessions
BEGIN
    UPDATE page_table_changes SET changes = changes + 1 WHERE name = 'sessions';
END;
