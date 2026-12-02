# The Vault and Secrets

Settings › Vault and Settings › Secrets. Moved from `atlas/api/AGENTS.md`.

Settings › Vault: `vault.list`, `vault.save`, `vault.update` (the whole entry, so a field may be
cleared), `vault.save_login`, `vault.update_login` (the whole login; a null `password` keeps the
saved one) and `vault.delete` (any entry) (`vault_handlers.py`, `contracts/registry_vault.py`).
No method answers a password: it crosses the wire only into the engine, as Grok Bot's Vault shows a
saved password to nobody. A listed entry carries `contact` or `login` (`VaultLogin`, no password),
or neither and `unreadable` for one that won't open with the Vault's key; its edit is
`INVALID_PARAMS` saying to remove it. A Vault the
engine can't open (no `ATLAS_VAULT_KEY`, or another key) is refused `UNAVAILABLE` with the reason;
an unknown id is `INVALID_PARAMS`. A password is a `SecretStr` on the wire (`gen_contracts`
renders it `string`), and nothing here logs a value. Settings › Secrets: `secret.list` (names and times, never a value),
`secret.save` (a `SecretStr`, replacing one of its name; a reserved name or a limit passed is
`INVALID_PARAMS` with the reason) and `secret.delete` (`cloud_secret_handlers.py`,
`contracts/registry_cloud_secrets.py`, `store.cloud_secrets`).
`contracts/vault.py` also declares the vault tools' arguments,
subclassing `atlas.vault_entries` so the tools, which may not import the API, check the same shapes.
