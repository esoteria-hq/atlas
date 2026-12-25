"""The Vault: the user's saved contact details and website logins, each entry sealed whole with
AES-256-GCM (docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md)."""

import base64
import binascii
import json
import logging
import secrets
import sqlite3
from contextlib import closing, suppress
from dataclasses import dataclass, replace
from typing import Literal, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr

from atlas import config, paths
from atlas.credential_values import remember
from atlas.store.db import open_database, transaction
from atlas.vault_entries import (
    ContactChange,
    ContactDetails,
    LoginChange,
    LoginDetails,
    PaymentCardChange,
    PaymentCardDetails,
    VaultKind,
    holds_saved_detail,
)

type MemoryRefusal = Literal["inTheVault", "vaultShut"]

logger = logging.getLogger(__name__)

KEY_NAME = "ATLAS_VAULT_KEY"
_NONCE = 12
_COLUMNS = "id, kind, sealed, created_at, updated_at, signing_up_in"
_KEY_CHECK = b"atlas vault key check"
_NOT_SET_UP = "Your Vault isn't available yet on your Atlas. Esoteria is setting it up."
_CANT_OPEN = (
    "Your Vault can't be opened right now. Your saved details are safe; Esoteria has to fix it on "
    "Atlas's side."
)
_NOT_SET_UP_HERE = (
    "Your Vault isn't set up on this computer yet. Run Atlas's install command again and it sets "
    "one up."
)
_CANT_OPEN_HERE = (
    "Your Vault can't be opened: its key on this computer isn't the one your details were saved "
    "with. They're safe, and open again once that key is back."
)


def _not_set_up() -> str:
    return _NOT_SET_UP_HERE if config.capabilities().local_vault_key_management else _NOT_SET_UP


def _cant_open() -> str:
    return _CANT_OPEN_HERE if config.capabilities().local_vault_key_management else _CANT_OPEN


_NOT_ITS_KEY = f"{KEY_NAME} isn't the one the Vault was sealed with"
_HELD_SECONDS = 24 * 60 * 60


class VaultUnavailable(Exception):
    """The Vault can't be opened. The message is the user's words; `cause`, the server's detail,
    is logged as it is raised."""

    def __init__(self, said: str, *, cause: str) -> None:
        super().__init__(said)
        self.cause = cause
        log = logger.warning if said in (_NOT_SET_UP, _NOT_SET_UP_HERE) else logger.error
        log("the Vault can't be opened: %s", cause)


class NoSuchEntry(LookupError): ...


class EntryUnreadable(NoSuchEntry): ...


class NoNewPassword(LookupError): ...


class NotReplaceable(Exception): ...


@dataclass(frozen=True)
class VaultEntry:
    """One saved entry: `details` holds contact, login, or payment card details."""

    id: str
    kind: VaultKind
    details: ContactDetails | LoginDetails | PaymentCardDetails
    created_at: float
    updated_at: float
    signing_up_in: str | None = None


_ENTRY_MODELS: dict[str, type[ContactDetails | LoginDetails | PaymentCardDetails]] = {
    "contact": ContactDetails,
    "login": LoginDetails,
    "payment_card": PaymentCardDetails,
}


@dataclass(frozen=True)
class UnreadableEntry:
    id: str
    kind: VaultKind
    created_at: float
    updated_at: float


def available() -> bool:
    """Whether the Vault can be offered. Only reads and logs nothing, so it never waits for the
    write lock the engine holds while it freezes a prompt."""
    server_key = _try_server_key()
    if server_key is None:
        return False
    if not paths.database().is_file():
        return True
    try:
        with closing(open_database()) as database:
            return opens_with(database, server_key)
    except sqlite3.Error:
        return True


def opens_with(database: sqlite3.Connection, server_key: bytes) -> bool:
    """Whether the Vault's key `server_key` opens what the Vault sealed: its key check opens with
    it, or there's no check yet or nothing sealed. Only reads, and logs nothing."""
    row = database.execute("SELECT vault_id, key_check FROM vault_key").fetchone()
    if row is None or _opens_check(_derived(server_key, str(row[0])), cast(bytes, row[1])):
        return True
    return not holds_sealed(database)


def entries(database: sqlite3.Connection) -> list[VaultEntry]:
    """Every entry that opens, oldest first; `unreadable` names the rest. Raises
    VaultUnavailable."""
    key = _key(database)
    opened: list[VaultEntry] = []
    for row in database.execute(f"SELECT {_COLUMNS} FROM vault_entries ORDER BY created_at, id"):
        try:
            opened.append(_opened(key, row))
        except EntryUnreadable:
            continue
    return opened


def unreadable(database: sqlite3.Connection) -> list[UnreadableEntry]:
    """Every entry that won't open with the Vault's key, oldest first. Raises VaultUnavailable."""
    key = _key(database)
    found: list[UnreadableEntry] = []
    for row in database.execute(f"SELECT {_COLUMNS} FROM vault_entries ORDER BY created_at, id"):
        try:
            _opened(key, row)
        except EntryUnreadable:
            entry_id, kind, _, created_at, updated_at, _ = row
            found.append(
                UnreadableEntry(
                    str(entry_id), cast(VaultKind, kind), float(created_at), float(updated_at)
                )
            )
    return found


def save_contact(
    database: sqlite3.Connection, details: ContactDetails, *, now: float
) -> VaultEntry:
    """A new contact entry. Raises VaultUnavailable."""
    return _saved(database, VaultEntry(secrets.token_hex(8), "contact", details, now, now))


def save_login(
    database: sqlite3.Connection,
    details: LoginDetails,
    *,
    now: float,
    signing_up_in: str | None = None,
) -> VaultEntry:
    """A new login; a generated one names the chat signing up with it. Raises VaultUnavailable."""
    entry_id = secrets.token_hex(8)
    return _saved(database, VaultEntry(entry_id, "login", details, now, now, signing_up_in))


def save_payment_card(
    database: sqlite3.Connection, details: PaymentCardDetails, *, now: float
) -> VaultEntry:
    """A new sealed payment card entry. Raises VaultUnavailable."""
    return _saved(database, VaultEntry(secrets.token_hex(8), "payment_card", details, now, now))


def _saved(database: sqlite3.Connection, entry: VaultEntry) -> VaultEntry:
    sealed = _seal(_key(database), entry)
    now = entry.created_at
    with transaction(database):
        database.execute(
            "INSERT INTO vault_entries (id, kind, sealed, created_at, updated_at, signing_up_in)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (entry.id, entry.kind, sealed, now, now, entry.signing_up_in),
        )
    return entry


def change_contact(
    database: sqlite3.Connection,
    entry_id: str,
    change: ContactChange | ContactDetails,
    *,
    now: float,
) -> VaultEntry:
    """A ContactChange changes only the fields it fills in; whole ContactDetails replace the
    entry. Raises NoSuchEntry, VaultUnavailable, and ValueError when it would leave no detail."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "contact")
        details = (
            change
            if isinstance(change, ContactDetails)
            else change.applied_to(cast(ContactDetails, saved.details))
        )
        return _replaced(database, key, saved, details, now)


def change_login(
    database: sqlite3.Connection,
    entry_id: str,
    change: LoginChange | LoginDetails,
    *,
    now: float,
) -> VaultEntry:
    """A LoginChange changes only the nickname and hint; whole LoginDetails replace the login and
    take any sign-up with it as gone through. Raises NoSuchEntry and VaultUnavailable."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "login")
        login = cast(LoginDetails, saved.details)
        if isinstance(change, LoginDetails):
            details = change.model_copy(update={"created_by": login.created_by})
            database.execute("DELETE FROM vault_new_passwords WHERE entry_id = ?", (entry_id,))
            return _replaced(database, key, replace(saved, signing_up_in=None), details, now)
        return _replaced(database, key, saved, change.applied_to(login), now)


def change_payment_card(
    database: sqlite3.Connection,
    entry_id: str,
    change: PaymentCardChange | PaymentCardDetails,
    *,
    now: float,
) -> VaultEntry:
    """A PaymentCardChange updates nickname/hint; PaymentCardDetails replaces the sealed card."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "payment_card")
        current = cast(PaymentCardDetails, saved.details)
        details = change if isinstance(change, PaymentCardDetails) else change.applied_to(current)
        return _replaced(database, key, saved, details, now)


def add_login_site(
    database: sqlite3.Connection, entry_id: str, origin: str, *, now: float
) -> VaultEntry:
    """Raises NoSuchEntry, VaultUnavailable, and ValueError when the login holds as many sites as
    it can."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "login")
        login = cast(LoginDetails, saved.details)
        if origin in login.sites:
            return saved
        details = LoginDetails.model_validate(
            {**login.model_dump(), "sites": [*login.sites, origin]}
        )
        return _replaced(database, key, saved, details, now)


def replace_generated_password(
    database: sqlite3.Connection,
    entry_id: str,
    password: SecretStr,
    *,
    session_id: str,
    now: float,
) -> VaultEntry:
    """Only for a sign-up the chat `session_id` is still making with the login. Raises
    NotReplaceable for any other login, NoSuchEntry and VaultUnavailable."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "login")
        login = cast(LoginDetails, saved.details)
        if login.created_by != "generated" or saved.signing_up_in != session_id:
            raise NotReplaceable(entry_id)
        return _replaced(database, key, saved, login.model_copy(update={"password": password}), now)


def sign_up_went_through(database: sqlite3.Connection, entry_id: str, *, now: float) -> VaultEntry:
    """From now on the login's password is the user's to change. Raises NoSuchEntry and
    VaultUnavailable."""
    key = _key(database)
    with transaction(database):
        saved = _entry(database, key, entry_id, "login")
        return _replaced(database, key, replace(saved, signing_up_in=None), saved.details, now)


def hold_new_password(
    database: sqlite3.Connection,
    entry_id: str,
    password: SecretStr,
    *,
    session_id: str,
    now: float,
) -> None:
    """Hold `password` until the chat's sign-in with it is said to work; fills use the saved one
    meanwhile. Raises NoSuchEntry and VaultUnavailable."""
    key = _key(database)
    remember(password.get_secret_value())
    with transaction(database):
        _entry(database, key, entry_id, "login")
        nonce = secrets.token_bytes(_NONCE)
        sealed = nonce + AESGCM(key).encrypt(
            nonce, password.get_secret_value().encode(), _held_for(entry_id, session_id)
        )
        database.execute(
            "DELETE FROM vault_new_passwords WHERE held_at < ?", (now - _HELD_SECONDS,)
        )
        database.execute(
            "INSERT INTO vault_new_passwords (entry_id, session_id, sealed, held_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (entry_id, session_id) DO UPDATE SET "
            "sealed = excluded.sealed, held_at = excluded.held_at",
            (entry_id, session_id, sealed, now),
        )


def new_password_worked(
    database: sqlite3.Connection, entry_id: str, *, session_id: str, now: float
) -> VaultEntry:
    """The held password replaces the saved one. Raises NoNewPassword when the chat holds none
    for the login (or held it over a day ago), NoSuchEntry and VaultUnavailable."""
    key = _key(database)
    with transaction(database):
        row = database.execute(
            "SELECT sealed FROM vault_new_passwords "
            "WHERE entry_id = ? AND session_id = ? AND held_at >= ?",
            (entry_id, session_id, now - _HELD_SECONDS),
        ).fetchone()
        if row is None:
            raise NoNewPassword(entry_id)
        blob = bytes(cast(bytes, row[0]))
        try:
            password = AESGCM(key).decrypt(
                blob[:_NONCE], blob[_NONCE:], _held_for(entry_id, session_id)
            )
        except (InvalidTag, ValueError):
            raise NoNewPassword(entry_id) from None
        saved = _entry(database, key, entry_id, "login")
        login = cast(LoginDetails, saved.details)
        database.execute("DELETE FROM vault_new_passwords WHERE entry_id = ?", (entry_id,))
        changed = login.model_copy(update={"password": SecretStr(password.decode())})
        return _replaced(database, key, saved, changed, now)


def new_passwords_held_in(
    database: sqlite3.Connection, session_id: str, *, now: float
) -> list[str]:
    rows = database.execute(
        "SELECT entry_id FROM vault_new_passwords WHERE session_id = ? AND held_at >= ? "
        "ORDER BY held_at",
        (session_id, now - _HELD_SECONDS),
    )
    return [str(entry_id) for (entry_id,) in rows]


def login(database: sqlite3.Connection, entry_id: str) -> LoginDetails:
    """The saved login `entry_id`, its password included: for a fill or the user's reveal only.
    Raises NoSuchEntry (EntryUnreadable for one that won't open) and VaultUnavailable."""
    return cast(LoginDetails, _entry(database, _key(database), entry_id, "login").details)


def payment_card(database: sqlite3.Connection, entry_id: str) -> PaymentCardDetails:
    """The saved payment card `entry_id`, number and CVC included: for checkout execution only.
    Raises NoSuchEntry (EntryUnreadable for one that won't open) and VaultUnavailable."""
    return cast(
        PaymentCardDetails, _entry(database, _key(database), entry_id, "payment_card").details
    )


def payment_cards(database: sqlite3.Connection) -> list[VaultEntry]:
    """Every readable saved payment card, oldest first. Raises VaultUnavailable."""
    return [entry for entry in entries(database) if entry.kind == "payment_card"]


def kind_of(database: sqlite3.Connection, entry_id: str) -> VaultKind | None:
    """The kind of the entry `entry_id`, or None when there is none; read without the key."""
    row = database.execute("SELECT kind FROM vault_entries WHERE id = ?", (entry_id,)).fetchone()
    return None if row is None else cast(VaultKind, row[0])


def delete(database: sqlite3.Connection, entry_id: str, *, kind: VaultKind | None = None) -> None:
    """Remove the entry `entry_id`, when it is of `kind` if one is named. Raises NoSuchEntry."""
    with transaction(database):
        removed = database.execute(
            "DELETE FROM vault_entries WHERE id = ? AND kind = coalesce(?, kind)", (entry_id, kind)
        ).rowcount
    if not removed:
        raise NoSuchEntry(entry_id)


def saved_details(database: sqlite3.Connection) -> list[str] | None:
    """Every detail, password and card number the Vault holds; None when it can't open now."""
    try:
        loaded = entries(database)
    except VaultUnavailable:
        return None if holds_sealed(database) else []
    else:
        out: list[str] = []
        for entry in loaded:
            details = entry.details
            if isinstance(details, ContactDetails):
                out.extend(details.details())
            elif isinstance(details, PaymentCardDetails):
                out.append(details.number.get_secret_value())
                out.append(details.cvc.get_secret_value())
            else:
                out.append(details.password.get_secret_value())
        return out


def memory_refusal(database: sqlite3.Connection, written: list[str]) -> MemoryRefusal | None:
    """Why memory keeps none of the new lines `written`; None when it may keep them all."""
    if not any(written):
        return None
    saved = saved_details(database)
    if saved is None:
        return "vaultShut"
    return "inTheVault" if any(holds_saved_detail(line, saved) for line in written) else None


def _entry(database: sqlite3.Connection, key: bytes, entry_id: str, kind: VaultKind) -> VaultEntry:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM vault_entries WHERE id = ? AND kind = ?",
        (entry_id, kind),
    ).fetchone()
    if row is None:
        raise NoSuchEntry(entry_id)
    return _opened(key, row)


def _replaced(
    database: sqlite3.Connection,
    key: bytes,
    saved: VaultEntry,
    details: ContactDetails | LoginDetails | PaymentCardDetails,
    now: float,
) -> VaultEntry:
    entry = VaultEntry(saved.id, saved.kind, details, saved.created_at, now, saved.signing_up_in)
    database.execute(
        "UPDATE vault_entries SET sealed = ?, updated_at = ?, signing_up_in = ? WHERE id = ?",
        (_seal(key, entry), now, entry.signing_up_in, saved.id),
    )
    return entry


def _key(database: sqlite3.Connection) -> bytes:
    return _vault_key(database, _server_key())


def sealing_key(database: sqlite3.Connection) -> bytes:
    """The Vault's key, for a store sealed beside the Vault. Raises VaultUnavailable."""
    return _key(database)


def _vault_key(database: sqlite3.Connection, server_key: bytes) -> bytes:
    if (key := _stored_key(database, server_key)) is not None:
        return key
    vault_id = secrets.token_hex(16)
    key = _derived(server_key, vault_id)
    nonce = secrets.token_bytes(_NONCE)
    check = nonce + AESGCM(key).encrypt(nonce, _KEY_CHECK, b"vault-key-check")
    with transaction(database):
        if (made := _stored_key(database, server_key)) is not None:
            return made
        database.execute(
            "INSERT INTO vault_key (only, vault_id, key_check) VALUES (1, ?, ?) "
            "ON CONFLICT (only) DO UPDATE SET vault_id = excluded.vault_id, "
            "key_check = excluded.key_check",
            (vault_id, check),
        )
    return key


def _stored_key(database: sqlite3.Connection, server_key: bytes) -> bytes | None:
    row = database.execute("SELECT vault_id, key_check FROM vault_key").fetchone()
    if row is None:
        return None
    key = _derived(server_key, str(row[0]))
    if _opens_check(key, cast(bytes, row[1])):
        return key
    if holds_sealed(database):
        raise VaultUnavailable(_cant_open(), cause=_NOT_ITS_KEY)
    return None


def _derived(server_key: bytes, vault_id: str) -> bytes:
    hkdf = HKDF(algorithm=hashes.SHA256(), length=32, salt=vault_id.encode(), info=b"atlas vault")
    return hkdf.derive(server_key)


def _opens_check(key: bytes, check: bytes) -> bool:
    try:
        return AESGCM(key).decrypt(check[:_NONCE], check[_NONCE:], b"vault-key-check") == _KEY_CHECK
    except (InvalidTag, ValueError):
        return False


_SEALED_IN = (
    ("vault_entries", "1"),
    ("cloud_secrets", "1"),
    ("own_model_key", "1"),
    ("background_model_key", "sealed IS NOT NULL"),
    ("subagent_model", "sealed IS NOT NULL"),
    ("model_subscription", "token IS NOT NULL"),
    ("subscription_backup", "token IS NOT NULL"),
)


def holds_sealed(database: sqlite3.Connection) -> bool:
    """Whether anything is sealed with the Vault's key: an entry, a secret for commands, the
    user's own model key, or the sign-in token for their Claude subscription. Only reads, and
    reads a database from before any of those tables as holding nothing; the installers ask it
    before making a new key (scripts/install.sh's VAULT_SEALED_CHECK)."""
    tables = {row[0] for row in database.execute("SELECT name FROM sqlite_master")}
    return any(
        database.execute(f"SELECT 1 FROM {table} WHERE {sealed} LIMIT 1").fetchone() is not None
        for table, sealed in _SEALED_IN
        if table in tables
    )


def _try_server_key() -> bytes | None:
    text = config.secret(KEY_NAME)
    if not text:
        return None
    try:
        key = base64.urlsafe_b64decode(text.strip())
    except (binascii.Error, ValueError):
        return None
    return key if len(key) == 32 else None


def _server_key() -> bytes:
    text = config.secret(KEY_NAME)
    if not text:
        raise VaultUnavailable(_not_set_up(), cause=f"the key file has no {KEY_NAME}")
    try:
        key = base64.urlsafe_b64decode(text.strip())
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise VaultUnavailable(
            _cant_open(), cause=f"{KEY_NAME} in the key file isn't a 32-byte key"
        )
    return key


def mask_saved_passwords(database: sqlite3.Connection) -> None:
    """Mask every saved password that opens; a Vault that isn't available has none to mask."""
    with suppress(VaultUnavailable):
        entries(database)


def _mask(details: LoginDetails | ContactDetails | PaymentCardDetails) -> None:
    if isinstance(details, LoginDetails):
        remember(details.password.get_secret_value())
        if details.totp_secret is not None:
            remember(details.totp_secret.get_secret_value())
    elif isinstance(details, PaymentCardDetails):
        remember(details.number.get_secret_value())
        remember(details.cvc.get_secret_value())


def _bound_to(entry_id: str, kind: str) -> bytes:
    return f"vault:{entry_id}:{kind}".encode()


def _held_for(entry_id: str, session_id: str) -> bytes:
    return f"vault-new-password:{entry_id}:{session_id}".encode()


def _seal(key: bytes, entry: VaultEntry) -> bytes:
    nonce = secrets.token_bytes(_NONCE)
    details = entry.details
    _mask(details)
    shape = (
        details.sealed_form()
        if isinstance(details, (LoginDetails, PaymentCardDetails))
        else details.model_dump()
    )
    plain = json.dumps(shape, ensure_ascii=False).encode()
    return nonce + AESGCM(key).encrypt(nonce, plain, _bound_to(entry.id, entry.kind))


def _opened(key: bytes, row: tuple[object, ...]) -> VaultEntry:
    entry_id, kind, sealed, created_at, updated_at, signing_up_in = row
    try:
        model = _ENTRY_MODELS[str(kind)]
        blob = bytes(cast(bytes, sealed))
        plain = AESGCM(key).decrypt(
            blob[:_NONCE], blob[_NONCE:], _bound_to(str(entry_id), str(kind))
        )
        details = model.model_validate_json(plain)
    except (KeyError, InvalidTag, ValueError, TypeError):
        raise EntryUnreadable(str(entry_id)) from None
    _mask(details)
    return VaultEntry(
        str(entry_id),
        cast(VaultKind, kind),
        details,
        cast(float, created_at),
        cast(float, updated_at),
        cast(str | None, signing_up_in),
    )
