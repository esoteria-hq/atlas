# Sign-in files are sealed with the Vault's key

Status: accepted (2026-12-04).

Google's verification of Gmail's restricted scopes asks that OAuth tokens be encrypted at rest,
with the key held in an HSM or a key management system of equivalent strength. Atlas kept each
connection's tokens as plain JSON in the profile's `credentials/` folder, 0600 in a 0700 folder,
so any copy of that folder (a backup, a sync folder, a profile zipped for support) held every
token in it.

## Decision

- **Every JSON file in `credentials/` is sealed**: OAuth tokens, pasted keys, the profile's own
  sign-in registrations with their client secrets, own apps and event bindings.
  `tokens.write_private` writes `{"v": 1, "sealed": <base64url of nonce, ciphertext and tag>}`,
  AES-256-GCM under a key HKDF-SHA256 derives from `ATLAS_VAULT_KEY` with its own purpose
  (`atlas credentials`), bound to the file's name, so one connection's file can't stand in for
  another's. With no Vault key nothing is written, as the Vault refuses, and a file this key
  can't open is never written over: the right key would still open it. `client.json` stays
  plain (`write_plain`): the desktop app reads it. The `.key` files (Atlas's keys to its own
  services) are not sign-ins and stay as they are.
- **No new key.** The Vault already has a key every installed Atlas holds and the same rule
  (made once, never replaced). A second key would be one more thing to back up and lose.
- **On a Mac the key lives in the login Keychain**, a generic password under service
  `ai.esoteria.atlas`, one per profile: account `ATLAS_VAULT_KEY` for the default profile
  (`~/.atlas`), `ATLAS_VAULT_KEY.<the first 16 hex digits of the SHA-256 of its folder>` for any
  other, so removing a throwaway profile never deletes the key `~/.atlas` needs. The installer
  adds it with `security -i` from stdin, so it is never in a process's arguments. The launch agent's shell reads `keys.env`, then
  the Keychain when `keys.env` has no Vault key, and stops when neither has one; launchd starts it
  again. Where there is no OS key store (Linux, Docker, the server) the key stays in the 0600
  key file as before.
- **The engine doesn't read the Keychain itself.** An item `security` makes lists `security` as
  the app it trusts, so the launch agent reads it with no prompt. The engine is a Python binary
  uv replaces on updates; read through the Security framework, the item would ask the user to
  allow each new binary, at login with nobody to answer, or would need any-app access, which is
  weaker. The engine keeps reading secrets only from its environment (`config.secret`).
- **Existing users move without losing anything.** A key in `keys.env` moves to the Keychain only
  once the Keychain reads it back the same, and leaves `keys.env` only after the engine has started
  from the launch agent that reads the Keychain, so an update cut short leaves it where the old
  launch agent finds it. A `keys.env` with more than one Vault key line, or one in another form,
  is left as it is: the engine uses its last line. A Keychain that won't take a new key leaves it
  in `keys.env` until the next install. A Keychain that can't be read (locked, over SSH, or the
  user pressed Deny) is never taken for one with no key: a new key is made only when `security`
  says the item isn't there (or for a profile made in that same run), and otherwise the installer
  changes nothing and keeps `keys.env`'s key, or stops and asks the user to unlock it. At
  start-up each process seals every plain file an older Atlas wrote, under one lock in the
  folder, before it reads or refreshes a credential, so no process puts back tokens another has
  just refreshed. Readers accept a plain file until then; running it twice changes nothing.

## What it protects against

A copy of the profile folder without the key opens nothing: a backup or sync of `~/.atlas`, a
zipped profile, a disk read without the user's login password (the login Keychain is encrypted
with it). It doesn't protect against a program running as the user: any such program can run
`security find-generic-password -w`, as it could read `keys.env`. On Linux and in Docker the key
sits beside the data (a Docker volume holds both), so sealing there guards only a copy of
`credentials/` taken without `keys.env`. Mail stored in `atlas.db` stays unsealed and relies on
FileVault.

## Consequences

- A profile whose Vault key is lost or replaced loses its sign-ins as well as its Vault. Its files
  stay as they are until the user removes each connection (which deletes the file even when it
  won't open) and connects again; removing an app's last connection also deletes the sign-in
  registration the profile keeps with that vendor (Apollo's, Notion's and each app's of the apps
  table), so connecting again registers anew rather than stopping at one the key can't open. A
  Connect with no connection of that app left registers anew over one that won't open, too.
  Signing in again over a file that won't open is refused while its connection is there, and the
  refusal names both ways forward: put the old Vault key back, or disconnect that app on
  Connectors and connect it again. The old key,
  found later, still opens what was never removed. The server's `set-key` checks only the Vault
  (`vault.opens`), so it doesn't yet refuse a key that would shut a profile's sign-ins.
- A profile that lost its key, whose `credentials/` holds sealed sign-ins or whose database holds
  anything the Vault sealed (a saved login, the user's own model key, a subscription's token, a
  secret, as `vault.holds_sealed` reads it), gets no new key from either installer
  (`install.sh`, `install.ps1`) or the Docker image's start: it stops and asks for the old key
  back as an `ATLAS_VAULT_KEY` line in `keys.env`, which the next install on a Mac moves to the
  Keychain. That covers a backup restored on a new computer without its Keychain, and a profile
  moved or renamed, whose Keychain item is named by its folder. A database it can't read stops it
  too.
- An engine or worker started on a profile that holds anything sealed, with no `ATLAS_VAULT_KEY`
  or one that opens none of it, refuses to start (exit 78), naming the profile and the key file
  the key goes back in, and the app on that computer shows the same words (2026-12-06,
  `atlas/vault_key_needed.py`). In Docker the words stay in the container's volume, which the app
  doesn't read: there `docker logs atlas` shows them and the app shows only that Atlas is out of
  reach. A server or a restored volume missing the key, or given another profile's, fails at once
  rather than failing each sign-in quietly.
- Every server's key file must hold `ATLAS_VAULT_KEY` before this ships. Without it, sign-ins
  there fail, and a refresh stops before it reaches the provider, so a provider that rotates
  refresh tokens (Xero, QuickBooks) never voids the old one for tokens Atlas couldn't keep.
- `--uninstall --remove-data` deletes that profile's Keychain item with it, and no other
  profile's; `--uninstall` keeps both.
