-- MCP App cards (atlas/store/mcp_app_cards.py): the app a custom or hosted MCP tool answered with,
-- kept for the step that called it, so the chat shows it under that reply. An app's page is kept
-- once per connection, address and content, however many steps show it.
CREATE TABLE mcp_app_pages (
    id TEXT PRIMARY KEY,
    connection_id TEXT NOT NULL,
    uri TEXT NOT NULL,
    -- sha256 of the page and the origins it declared: the same app served again is this row.
    digest TEXT NOT NULL,
    html TEXT NOT NULL,
    -- JSON lists of https origins the app declared (its `_meta.ui.csp`).
    connect_domains TEXT NOT NULL DEFAULT '[]',
    resource_domains TEXT NOT NULL DEFAULT '[]',
    UNIQUE (connection_id, uri, digest)
);

CREATE TABLE mcp_app_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    server TEXT NOT NULL,
    tool TEXT NOT NULL,
    page_id TEXT NOT NULL REFERENCES mcp_app_pages (id),
    -- JSON: the arguments the tool was called with, and its CallToolResult as the server sent it.
    tool_input TEXT NOT NULL,
    tool_result TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (session_id, tool_call_id)
);

CREATE INDEX mcp_app_cards_page ON mcp_app_cards (page_id);
