-- A login the Vault generated at a sign-up names the chat signing up with it until the sign-up
-- went through; only that chat may replace a password the page rejected before the account
-- existed (atlas/store/vault.py). Null for every other login, and once the sign-up went through.
ALTER TABLE vault_entries ADD COLUMN signing_up_in TEXT;
