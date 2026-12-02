-- The Vault's own key (atlas/store/vault.py): a random id its entries' key is derived with from
-- ATLAS_VAULT_KEY, so an entry copied into another profile's Vault never opens there, and a known
-- value sealed with that key, so a server key that doesn't open the Vault refuses every save
-- instead of sealing new entries under another key. One row, made with the Vault's first use.
CREATE TABLE vault_key (
    only INTEGER PRIMARY KEY CHECK (only = 1),
    vault_id TEXT NOT NULL,
    key_check BLOB NOT NULL
);
