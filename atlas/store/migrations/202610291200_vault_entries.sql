-- The Vault: each entry sealed whole (atlas/store/vault.py), so no label, name, address, phone,
-- email or hint is ever a readable column. 'login' is allowed from the start, so no rebuild.
CREATE TABLE vault_entries (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('contact', 'login')),
    sealed BLOB NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
