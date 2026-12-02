-- A Connect card the user asked for by a server's address (ask_to_connect's server_url, Grok Bot's
-- AddMcpServer): the custom MCP server it waits for; '' for a card for a connector.
ALTER TABLE connect_cards ADD COLUMN server_url TEXT NOT NULL DEFAULT '';
