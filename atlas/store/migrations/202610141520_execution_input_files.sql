-- An uploaded clarification belongs to its exact task and question, independently of a Device.
CREATE TABLE execution_input_files (
 file_id TEXT PRIMARY KEY REFERENCES message_files(id) ON DELETE CASCADE,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 question_id TEXT NOT NULL
);
