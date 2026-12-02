-- Secrets the user saved for the cloud computer's commands (`store.cloud_secrets`), each sealed
-- with the Vault's key and bound to its name.
CREATE TABLE cloud_secrets (
    name TEXT PRIMARY KEY,
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
