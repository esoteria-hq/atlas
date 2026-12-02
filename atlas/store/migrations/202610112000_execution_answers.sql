-- Retain the exact question and authenticated answer for execution-card history.
CREATE TABLE execution_answers (
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 question_id TEXT NOT NULL,
 questions_json TEXT NOT NULL,
 answer TEXT NOT NULL,
 answered_at REAL NOT NULL,
 PRIMARY KEY(task_id, question_id)
);
