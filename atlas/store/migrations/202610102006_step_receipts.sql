-- Rep-supplied evidence resolves an unknown step without erasing its original outcome.
CREATE TABLE task_step_receipts (
    task_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('completed','failed')),
    receipt TEXT NOT NULL,
    original_output TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY(task_id,call_id),
    FOREIGN KEY(task_id,call_id) REFERENCES task_steps(task_id,call_id) ON DELETE CASCADE
);
