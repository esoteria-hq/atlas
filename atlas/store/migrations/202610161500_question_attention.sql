-- A chat's question the rep set aside with Not now (`execution_attention.question_not_now`): its
-- run keeps waiting for the answer, and the card in the chat comes back at `until_at`, the next
-- 8am in the rep's time zone. A chat's run has no Atlas card, so it isn't in execution_attention.
CREATE TABLE question_attention (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 until_at REAL NOT NULL
);
