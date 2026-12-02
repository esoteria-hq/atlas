-- The user's own model key (`store.model_keys`): the provider and model they chose, the key sealed
-- with the Vault's key and bound to its provider, and whether the provider last refused it.
CREATE TABLE own_model_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    sealed BLOB NOT NULL,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT
);
-- Which Plan the gateway last named for this profile (`bearer.named_plan`): 'own-key' runs only
-- on the user's own key; a profile never told runs on Atlas's.
CREATE TABLE model_plan (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    plan TEXT NOT NULL
);
