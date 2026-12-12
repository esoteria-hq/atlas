"""An engine on a profile that holds something sealed with the Vault key, ATLAS_VAULT_KEY (a
sign-in in the credentials folder, `tokens.sealed_files`, or a row the Vault sealed,
`vault.holds_sealed`, as the installers ask before making a key), stops as it starts when it has
no key, or one that doesn't open the Vault (or, with nothing sealed in the Vault, none of the
sign-ins): it would otherwise start and fail every sign-in, refresh and Vault use quietly, and seal
what it kept with the wrong key. A profile with nothing sealed starts without one, as a fresh
install does. An engine whose key isn't one (not 32 bytes in URL-safe base64) stops whatever the
profile holds, as it could neither seal nor open anything.

The engine (`api.app`, as `atlas serve` or any other process makes it) and `atlas worker` call
`refuse_without_vault_key` first, before anything reads or refreshes a credential. It says why
on stderr, where the service's log keeps it, and leaves the same words in the profile
(`paths.engine_cant_start`), when its folder is there, for the app on this computer, which can't
reach the engine to ask; an engine that starts takes them away. It changes nothing else, and says
the same words each time, so a supervisor starting it again ends where the first start did until
the key is back."""

import sqlite3
import sys
from contextlib import closing, suppress

from atlas import config, paths
from atlas.integrations import tokens
from atlas.store import vault

# EX_CONFIG, as the Mac launch agent's shell exits with no Vault key (install-unix/services.sh); the
# Linux unit doesn't start an engine again that exited with it.
NO_VAULT_KEY = 78
KEYCHAIN_SERVICE = "ai.esoteria.atlas"


def refuse_without_vault_key() -> None:
    """Exits with NO_VAULT_KEY when the profile holds something sealed and this engine has no
    Vault key, or one that doesn't open it, or when it has one that isn't a key."""
    note = paths.engine_cant_start()
    said = _why_not()
    if said is None:
        note.unlink(missing_ok=True)
        return
    print(said, file=sys.stderr, flush=True)
    # A profile folder that isn't there yet (or can't be written) has no app reading it, and the
    # refusal must still exit NO_VAULT_KEY: a crash would have the Linux unit start it again.
    with suppress(OSError):
        note.write_text(said + "\n", encoding="utf-8")
    sys.exit(NO_VAULT_KEY)


def _why_not() -> str | None:
    key = config.secret(tokens.VAULT_KEY_NAME)
    server_key = tokens.vault_key_bytes(key) if key else None
    if key and server_key is None:
        return _not_a_key()
    opens = _vault_opens(server_key)
    if opens is None:
        opens = _a_sign_in_opens(server_key)
    if opens is not False:
        return None
    return _another_key() if key else _no_key()


def _vault_opens(server_key: bytes | None) -> bool | None:
    """Whether the key (none opens nothing) opens what the Vault sealed, by the Vault's own key
    check; None when it holds nothing sealed or its database can't be read: one a killed write
    left unfinished outside WAL (a hot journal, which only a connection that may write rolls back)
    or another process locks. The engine then starts and `db.connect` recovers it, as before this
    check, and the check itself never writes (SQLite leaves only its empty log and index beside a
    WAL database), so a refusal leaves the profile as it was."""
    database = paths.database().absolute()
    if not database.exists():
        return None
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
            if not vault.holds_sealed(connection):
                return None
            return server_key is not None and vault.opens_with(connection, server_key)
    except sqlite3.Error:
        return None


def _a_sign_in_opens(server_key: bytes | None) -> bool | None:
    """Whether the key opens one of the credentials folder's sealed sign-ins; None when it holds
    none. Asked only when the Vault holds nothing sealed: otherwise the Vault's own check decides.
    One is enough: a file copied in under another name opens with no key, which says nothing of
    the key."""
    sealed = tokens.sealed_files()
    if not sealed:
        return None
    return server_key is not None and any(tokens.opens_with(path, server_key) for path in sealed)


def _no_key() -> str:
    home = paths.atlas_home()
    key_file = (
        paths.key_file() if config.capabilities().local_vault_key_management else paths.SERVER_KEYS
    )
    words = (
        f"The Vault key is missing. {home} holds sign-ins or Vault items sealed with its Vault key,"
        f" and this engine has no {tokens.VAULT_KEY_NAME}, so each of them would fail. Put the"
        " profile's key back, as a new key won't open them: add the line"
        f" {tokens.VAULT_KEY_NAME}=<the profile's key> to {key_file}."
    )
    if sys.platform == "darwin":
        words += (
            f" On a Mac, Atlas keeps the key in the login Keychain, under {KEYCHAIN_SERVICE}"
            " (Keychain Access shows it): unlock the Keychain, or put the key in"
            f" {paths.key_file()}."
        )
    return f"{words} {_starting_again()}"


def _another_key() -> str:
    key_file = (
        paths.key_file() if config.capabilities().local_vault_key_management else paths.SERVER_KEYS
    )
    return (
        f"The Vault key doesn't match: {paths.atlas_home()} was sealed with another key, so this"
        f" engine's {tokens.VAULT_KEY_NAME} opens none of its sign-ins or Vault items, and what it"
        " sealed now would open only with this one. Put the profile's own key in"
        f" {key_file}, on the line {tokens.VAULT_KEY_NAME}=<the profile's key>. {_starting_again()}"
    )


def _not_a_key() -> str:
    key_file = (
        paths.key_file() if config.capabilities().local_vault_key_management else paths.SERVER_KEYS
    )
    return (
        f"The Vault key isn't valid. This engine's {tokens.VAULT_KEY_NAME} isn't a 32-byte key in"
        " URL-safe base64 (44 characters, as the installer makes one), so no sign-in or Vault item"
        " could be sealed or opened with it. Put the profile's own key in"
        f" {key_file}, on the line {tokens.VAULT_KEY_NAME}=<the profile's key>. {_starting_again()}"
    )


def _starting_again() -> str:
    """How Atlas starts again once the key is back, by what starts its engine: the server's
    service for a profile there; Atlas's image (ATLAS_IN_DOCKER, set by its Dockerfile), whose
    container stops with the engine and can't be entered, so its keys.env is changed from another
    container on the volume, as docs/self-hosting.md shows; on a Mac and a PC, the launch agent and
    the Scheduled Task's runner (scripts/windows_service.py), which start it again at most every
    10 s, reading the key again; on Linux, the installer's systemd unit, which doesn't start again
    an engine that exited with NO_VAULT_KEY, or its loop where there's no systemd, which stops and
    which the installer starts again."""
    if not config.capabilities().local_vault_key_management:
        return "Then restart this profile's engine service."
    if paths.in_docker():
        return (
            "In Docker, do that from a container of its own on the same volume (docker run --rm"
            " -it -v atlas-data:/data --entrypoint sh ghcr.io/esoteria-hq/atlas), then run"
            " docker restart atlas."
        )
    if sys.platform in ("darwin", "win32"):
        return "Atlas then starts again by itself within 10 seconds."
    return (
        "Then start Atlas again: run the installer again, or systemctl --user restart atlas where"
        " systemd runs it."
    )
