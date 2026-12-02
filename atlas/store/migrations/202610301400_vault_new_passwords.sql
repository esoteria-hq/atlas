-- A different password typed into a Secure Form for a saved login, held beside it, sealed with the
-- Vault's key, until the chat that typed it says the sign-in with it worked (atlas/store/vault.py).
-- Until then the saved password stays the one fills use, so a mistyped one never replaces it.
CREATE TABLE vault_new_passwords (
    entry_id TEXT NOT NULL REFERENCES vault_entries (id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    sealed BLOB NOT NULL,
    held_at REAL NOT NULL,
    PRIMARY KEY (entry_id, session_id)
);
