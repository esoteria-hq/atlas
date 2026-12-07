# The Vault

How the Vault seals the user's contact details and website logins, how a login leaves it, fill references, generated passwords, and what memory never repeats of it. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

The user's saved contact details and website logins (`docs/specs/2026-10-29-cloud-computer.md`, The
Vault). `store/vault.py` keeps each entry in `vault_entries` sealed whole with AES-256-GCM
under a key derived (HKDF) from `ATLAS_VAULT_KEY` in the key file (the server's
`/etc/atlas/keys.env`; a Self-hosted Atlas's `keys.env` in its profile, which `scripts/install.sh`
makes once, or on a Mac the login Keychain the launch agent reads it from) and the Vault's random id
(`vault_key`), so an entry copied into another profile's Vault never opens there; each is bound to
its id and kind; only the kind and times are columns. `vault_key` also holds a value sealed with the
key: while the Vault holds entries, a key that doesn't open it raises `VaultUnavailable` for every
read and save (`available()` false) rather than sealing new entries under it; an empty Vault takes
the new key. Without the key it raises `VaultUnavailable`, never storing plain text. Three stores
are sealed beside the Vault with its key (`sealing_key`) and count as entries for that check: the
cloud computer's Secrets (`store/cloud_secrets.py`), the user's Own model key and the sign-in
token for their Claude subscription, when one was pasted (both `store/model_keys.py`, the token
in `model_subscription`;
`vault._SEALED_IN`). The files in the profile's `credentials/` folder, the sign-ins' tokens and
keys among them, are sealed under another key derived from `ATLAS_VAULT_KEY`, outside the
database and the Vault's check (`integrations/tokens.py`,
docs/adr/2026-12-04-sign-in-files-are-sealed-with-the-vault-key.md), so `holds_sealed` doesn't
count them. One entry that
won't open is left out of `entries` and named by `unreadable` (by `login` and the changes,
`EntryUnreadable`, a `NoSuchEntry`), for the user to remove in Settings › Vault.
The entries' shapes and the vault tools' arguments are `atlas/vault_entries.py`, a leaf the store,
the tools and `api/contracts/vault.py` share. A login (`LoginDetails`: sites kept as origins,
username, a `SecretStr` password, nickname, hint, `created_by` user, secure_form or generated)
leaves the store with its password only through `vault.login`, for a private fill: no engine
method answers a password, so the user can't show one in Settings › Vault either: it reads
"Saved password, hidden". Every password the store seals, holds or opens is masked in everything
Atlas reads or keeps (`credential_values.remember`), and the engine masks every saved one as it
starts (`vault.mask_saved_passwords`, from `api/app.py`'s `_profile_database`), so a page or email
echoing one reads `[REDACTED]` to the model;
a value under eight characters is passed over, as every remembered credential is. The model knows
a login by its fill references
(`vault.<id>.username`, `vault.<id>.password`, `fill_reference`), never its username or password.
At a sign-up where the user lets Atlas pick, the Vault makes the password: `atlas/vault_passwords.py`
(`PasswordRules`, the page's rules as the model reads them, refused when they allow fewer than
`SHORTEST`, eight, characters; `generated_password`, from `secrets`, 20 characters
where the page allows)
into a login `created_by` generated whose `signing_up_in` column names the chat signing up. Only
that chat replaces its password (`vault.replace_generated_password`, `NotReplaceable` otherwise),
until `vault.sign_up_went_through` or a whole-login change (Settings › Vault, a Secure Form) clears
it. A login typed into a Secure Form is kept by `approvals/secure_form_saves.py`.
Memory never repeats a detail the Vault holds, a contact's address, phone or email or a login's
password, and keeps nothing while the Vault holds entries it can't open (`saved_details` is None):
`vault.memory_refusal` says which, for every write. `tools/memory.py` refuses by it and points at
the Vault; the memory writer (`memory.store.change_for_rep`, which may not import the store) takes
it as its required `kept_out`, from the edit handlers and the memory upkeep, so the user's edits,
Keep, Undo and the upkeep's learnings are refused as `inTheVault` or `vaultShut`. The same check
covers daily evidence, including quoted words, sender, recipient, subject and channel, and the
Rolodex reading's memory hand-overs. While the Vault
can't be opened the upkeep asks nothing and reads the same messages next time. Memory may say
where a detail is. A prospect's email or phone isn't the Vault's, so memory keeps it.
