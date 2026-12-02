-- Each connected account's actions' permission levels (GLOSSARY: Permission level), set by the
-- user on the account's Connectors page. No row means the action is on, on Auto-review, with its
-- drafts on. Off is the row's toggle, so switching it back on keeps the level it had. A custom or
-- hosted MCP tool's toggle stays its `enabled` flag in custom_mcp.tools, where a changed tool
-- contract switches it off; its level is kept here. Gone with its connection.
CREATE TABLE permission_levels (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    level TEXT NOT NULL CHECK (level IN ('always_allow', 'auto_review', 'needs_approval')),
    -- Grok's Drafts off, on an action that makes drafts: its sends skip the draft card.
    drafts_off INTEGER NOT NULL CHECK (drafts_off IN (0, 1)),
    changed_at REAL NOT NULL,
    PRIMARY KEY (connection_id, action)
);
