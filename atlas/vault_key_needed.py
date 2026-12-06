"""An engine on a profile that holds something sealed with the Vault key, ATLAS_VAULT_KEY (a
sign-in in the credentials folder, `tokens.holds_sealed`, or a row the Vault sealed,
`vault.holds_sealed`, as the installers ask before making a key), stops as it starts when it has
no key: it would otherwise start and fail every sign-in, refresh and Vault use quietly. A profile
with nothing sealed starts without one, as a fresh install does.

The engine (`api.app`, as `atlas serve` or any other process makes it) and `atlas worker` call
`refuse_without_vault_key` first, before anything reads or refreshes a credential. It says why
on stderr, where the service's log keeps it, and leaves the same words in the profile
(`paths.engine_cant_start`) for the app on this computer, which can't reach the engine to ask;
an engine that starts takes them away. It changes nothing else, and says the same words each
time, so a supervisor starting it again ends where the first start did until the key is back."""

import sqlite3
import sys
from contextlib import closing

from atlas import config, paths
from atlas.integrations import tokens
from atlas.store import vault

# EX_CONFIG, as the Mac launch agent's shell exits with no Vault key (scripts/install.sh); the
# Linux unit doesn't start an engine again that exited with it.
NO_VAULT_KEY = 78
KEYCHAIN_SERVICE = "ai.esoteria.atlas"


def refuse_without_vault_key() -> None:
    """Exits with NO_VAULT_KEY when the profile holds something sealed and this engine has no
    Vault key."""
    note = paths.engine_cant_start()
    if config.secret(tokens.VAULT_KEY_NAME) or not _holds_sealed():
        note.unlink(missing_ok=True)
        return
    said = _refusal()
    print(said, file=sys.stderr, flush=True)
    note.write_text(said + "\n")
    sys.exit(NO_VAULT_KEY)


def _holds_sealed() -> bool:
    """A database it can't read counts as holding nothing: one a killed write left unfinished
    outside WAL (a hot journal, which only a connection that may write rolls back) or another
    process locks. The engine then starts and `db.connect` recovers it, as before this check, and
    the check itself never writes, so a refusal leaves the profile as it was."""
    if tokens.holds_sealed():
        return True
    database = paths.database()
    if not database.exists():
        return False
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
            return vault.holds_sealed(connection)
    except sqlite3.Error:
        return False


def _refusal() -> str:
    home = paths.atlas_home()
    key_file = paths.key_file() if config.self_hosted() else paths.SERVER_KEYS
    words = (
        f"Atlas won't start: {home} holds sign-ins or Vault items sealed with its Vault key, and"
        f" this engine has no {tokens.VAULT_KEY_NAME}, so each of them would fail. Put the"
        f" profile's key back: add the line {tokens.VAULT_KEY_NAME}=<the profile's key> to"
        f" {key_file} and start Atlas again. A new key won't open them."
    )
    if sys.platform == "darwin":
        words += (
            f" On a Mac, Atlas keeps the key in the login Keychain, under {KEYCHAIN_SERVICE}"
            " (Keychain Access shows it): unlock the Keychain, or put the key in"
            f" {paths.key_file()}."
        )
    return words
