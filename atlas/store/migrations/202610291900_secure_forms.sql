-- A Secure Form (GLOSSARY: Secure Form): a run asks the user to type private values that go
-- straight into fields on its cloud computer's page. The row holds what the card shows and how it
-- ended, never a value: those stay in the engine's memory (atlas/store/secure_forms.py).
CREATE TABLE secure_forms (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    -- The page's origin from the address bar, the card's title, and what was asked: each field's
    -- id, label, kind, whether it is secret, and its target on the page (JSON).
    origin TEXT NOT NULL,
    reason TEXT NOT NULL,
    fields TEXT NOT NULL,
    login INTEGER NOT NULL DEFAULT 0,
    submit_after_fill INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'waiting'
        CHECK (state IN ('waiting', 'filled', 'declined', 'on_screen', 'ended')),
    asked_at REAL NOT NULL,
    settled_at REAL,
    -- Once filled: each field's id, status and the service's words (JSON), and whether Enter was
    -- pressed after a one-field code.
    receipt TEXT,
    submitted INTEGER NOT NULL DEFAULT 0,
    UNIQUE (session_id, tool_call_id)
);
CREATE INDEX secure_forms_by_task ON secure_forms(task_id);
