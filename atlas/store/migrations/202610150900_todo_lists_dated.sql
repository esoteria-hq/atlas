-- When each Task's To-do list last changed, so a new Task in the session continues the newest.
ALTER TABLE task_todos ADD COLUMN updated_at REAL NOT NULL DEFAULT 0;
