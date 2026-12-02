-- A chat's question once the user answered it: what was asked and each question's answer, so its
-- settled line ("Question · Your answer") outlives the window that answered it
-- (atlas/store/chat_question_answers.py).
CREATE TABLE chat_question_answers (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    question_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    questions TEXT NOT NULL,
    answers TEXT NOT NULL,
    answered_at REAL NOT NULL,
    PRIMARY KEY(task_id, question_id)
);
CREATE INDEX chat_question_answers_by_session ON chat_question_answers(session_id);
