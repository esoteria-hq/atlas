-- What Save's latest try of a provider's model found (`store.tried_models`): 1, the provider ran a
-- chat's call with a tool on it; 0, the provider said the model itself can't (it takes no tools,
-- or the API Atlas calls doesn't serve it). Settings › Model's list offers or leaves it out by
-- this before its name rules.
CREATE TABLE tried_models (
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    runs INTEGER NOT NULL CHECK (runs IN (0, 1)),
    tried_at REAL NOT NULL,
    PRIMARY KEY (provider, model)
) WITHOUT ROWID;
