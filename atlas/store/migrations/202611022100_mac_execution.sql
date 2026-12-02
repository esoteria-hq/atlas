-- Each computer's Execution setting, Grok Bot's "Execution on this computer"
-- (atlas/store/mac_execution.py): a computer with no row asks every time.
CREATE TABLE mac_execution (
    device_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('ask', 'always', 'never')),
    changed_at REAL NOT NULL
);
