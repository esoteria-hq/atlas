-- The user's standing note for each connector (`SetConnectorInstructions`), by the connector's id:
-- a connected app's provider (hubspot), or a custom connector's connection id. Kept apart from
-- any one account, so it holds for every account of the app and through a reconnect.
CREATE TABLE connector_instructions (
    connector TEXT PRIMARY KEY,
    instructions TEXT NOT NULL CHECK (instructions <> ''),
    saved_at REAL NOT NULL
);
