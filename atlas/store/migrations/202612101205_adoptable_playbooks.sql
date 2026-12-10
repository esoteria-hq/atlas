-- Adoptable Playbooks: link routines to live Playbook skills while persisting only
-- the user's personal preferences and working cursor state (never a frozen copy of SKILL.md).
CREATE TABLE playbook_adoptions (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    playbook_id TEXT NOT NULL,
    preferences_json TEXT NOT NULL DEFAULT '{}',
    state_json TEXT NOT NULL DEFAULT '{}',
    adopted_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX idx_playbook_adoptions_playbook_id ON playbook_adoptions(playbook_id);
