"""A connection's secret, its OAuth tokens or the key the rep pasted: one JSON file per connection
in the profile's credentials folder, and the lock beside it that one process at a time holds to
refresh them.

Each file is written whole and replaced atomically, created 0600 inside a 0700 folder, so only
the profile's own user can read it (`write_private`, which a profile's own sign-in registrations,
own apps and event bindings are kept by too), and sealed with AES-256-GCM under a key derived from
the Vault's key, ATLAS_VAULT_KEY, so a copy of the folder without that key holds no secret
(docs/adr/2026-12-04-sign-in-files-are-sealed-with-the-vault-key.md). Secrets are never put in
the database, logs or the wire.
"""

import base64
import binascii
import contextlib
import json
import logging
import os
import secrets
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from atlas import config, file_locks, paths
from atlas.credential_values import remember
from atlas.crm_account import CrmAccount
from atlas.file_locks import LockFile
from atlas.integrations.oauth_account import Account
from atlas.workspace import Workspace

logger = logging.getLogger(__name__)

VAULT_KEY_NAME = "ATLAS_VAULT_KEY"
# A sealed file: {"v": 1, "sealed": <base64url of a 12-byte nonce, then the ciphertext and tag>}.
_SEALED_FORM = 1
_NONCE = 12


_NO_KEY = "Atlas can't keep or open its sign-ins: its Vault's key is missing or changed."
_ANOTHER_KEY = (
    "Atlas can't open a sign-in it kept: it was sealed with a Vault key this Atlas doesn't have."
    " Put your old Vault key back, or disconnect that app on Connectors and connect it again."
)


class CredentialsShut(ValueError):
    """A credentials file can't be sealed or opened here: the key file has no Vault key, or not
    the one the file was sealed with, or the file was sealed under another name. The message is
    the user's words; `cause`, the detail, is logged as it is raised."""

    def __init__(self, cause: str, *, said: str = _NO_KEY) -> None:
        super().__init__(said)
        self.cause = cause
        logger.warning("a credentials file can't be sealed or opened: %s", cause)


def prime_credentials() -> None:
    """Register saved secrets before old history or unrelated tools can reach a model, and seal
    each file an Atlas from before sealing wrote in plain text. Every process does this before it
    reads or refreshes a credential, one process at a time (the folder's sealing lock), so no
    process seals a file it read before another refreshed the tokens in it.

    Unreadable/corrupt unused registrations stay unusable through their normal loader; never
    log their text. Read only the private transport's known fields, not account metadata.
    """
    folder = paths.credentials_dir()
    unsealed: list[str] = []
    if folder.is_dir():
        with file_locks.held(folder / ".sealing.lock"):
            for path in sorted(folder.glob("*.json")):
                try:
                    stored = _primed(path, unsealed)
                except (OSError, ValueError):
                    logger.warning("An unused private credential registration could not be loaded.")
                    continue
                _remember_fields(stored)
    if unsealed:
        logger.warning(
            "%d credentials files stay in plain text until the key file has %s: %s",
            len(unsealed),
            VAULT_KEY_NAME,
            unsealed[0],
        )
    for path in folder.glob("*.key"):
        try:
            raw = path.read_bytes()
        except OSError:
            logger.warning("An unused private credential key could not be loaded.")
            continue
        try:
            text = raw.decode("utf-8").strip()
        except UnicodeDecodeError:
            # Raw 32-byte HMAC/cursor keys (request-keys.key, research-cursors.key) are binary.
            continue
        if text:
            remember(text)


def _primed(path: Path, unsealed: list[str]) -> object:
    """What `path` holds, sealed now if an older Atlas wrote it in plain text; with no key to seal
    it with, left as it is and its reason added to `unsealed`."""
    stored: object = json.loads(path.read_text())
    if _is_sealed(stored):
        return _opened(path, cast(dict[str, object], stored))
    try:
        write_private(path, stored)
    except CredentialsShut as shut:
        unsealed.append(shut.cause)
    return stored


def _remember_fields(stored: object) -> None:
    if not isinstance(stored, dict):
        return
    data = cast(dict[str, object], stored)
    for field in ("access_token", "refresh_token", "key", "client_secret", "deepgram"):
        value = data.get(field)
        if isinstance(value, str):
            remember(value)
    kept = data.get("secrets")
    if isinstance(kept, dict):
        for value in cast(dict[str, object], kept).values():
            if isinstance(value, str):
                remember(value)


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    # Unix seconds at expiry; None means valid until revoked or refused.
    expires_at: float | None
    # The scopes the account actually granted, which may be fewer than Atlas asked for.
    scopes: tuple[str, ...]
    # Where the account's API is when the provider's token answer says so (Pipedrive's
    # `api_domain`, its company's own address); "" for a provider whose API has one address.
    api_domain: str = ""
    # The OAuth client they were issued to, where the profile registered its own (Apollo); empty
    # where the server's client is the provider's only one.
    client_id: str = ""
    # The company the sign-in was for, where the provider names it beside the code on the return
    # rather than in its token answer (Intuit's `realmId`); empty for any other.
    company: str = ""
    # Zoho Desk's portal, verified against the token's organization binding on first connection.
    organization: str = ""

    # Some providers identify the person and workspace in the token exchange itself.
    account: Account | None = None

    def __post_init__(self) -> None:
        remember(self.access_token)
        remember(self.refresh_token)


class TokensLock:
    """One process's hold on a connection's tokens while it refreshes them: an OS lock on a file
    beside them, so `atlas serve` and `atlas worker` never refresh the same connection at once.
    The OS lets it go when the process ends, however it ends."""

    def __init__(self, connection_id: str) -> None:
        self._path = paths.credentials_dir() / f"{connection_id}.lock"
        self._held: LockFile | None = None

    def take(self) -> bool:
        """Hold the lock if no other process does; whether it is now held. Never waits."""
        _credentials_folder()
        held = LockFile(self._path)
        if not held.take(wait=False):
            held.close()
            return False
        self._held = held
        return True

    def release(self) -> None:
        if self._held is not None:
            self._held.close()
            self._held = None


def save_tokens(connection_id: str, tokens: Tokens) -> None:
    remember(tokens.access_token)
    remember(tokens.refresh_token)
    write_private(_secret_file(connection_id), asdict(tokens))


def save_key(connection_id: str, key: str, *, secrets: Mapping[str, str] | None = None) -> None:
    """The key a key connection (Instantly) was made with, kept where tokens are; it never
    refreshes."""
    remember(key)
    for value in (secrets or {}).values():
        remember(value)
    write_private(
        _secret_file(connection_id), {"key": key, **({"secrets": dict(secrets)} if secrets else {})}
    )


def load_key(connection_id: str) -> str | None:
    try:
        stored = read_private(_secret_file(connection_id))
    except FileNotFoundError:
        return None
    key = cast(dict[str, object], stored).get("key") if isinstance(stored, dict) else None
    remember(key if isinstance(key, str) else None)
    return key if isinstance(key, str) else None


def load_key_secrets(connection_id: str) -> dict[str, str]:
    """Keep secondary credentials in the private key file, separate from connection settings."""
    try:
        stored = cast(dict[str, object], read_private(_secret_file(connection_id))).get(
            "secrets", {}
        )
    except CredentialsShut:
        raise
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(stored, dict):
        return {}
    raw = cast(dict[object, object], stored)
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        return {}
    secrets = cast(dict[str, str], raw)
    for value in secrets.values():
        remember(value)
    return secrets


def write_private(path: Path, data: object) -> None:
    """`data` as JSON at `path` in the credentials folder, sealed, written whole and replaced
    atomically, readable by the profile's own user only. Each write stages its own file, so two at
    once never mix: the last to land is what is read. Raises CredentialsShut with no Vault key, so
    nothing is written in plain text, and over a file this key can't open, which the right key
    would still open."""
    path = _in_credentials_folder(path)
    key = _sealing_key()
    _opens_if_sealed(path)
    nonce = secrets.token_bytes(_NONCE)
    sealed = nonce + AESGCM(key).encrypt(nonce, json.dumps(data).encode(), _bound_to(path))
    write_plain(path, {"v": _SEALED_FORM, "sealed": base64.urlsafe_b64encode(sealed).decode()})


def write_plain(path: Path, data: object) -> None:
    """`data` as plain JSON at `path`, written whole and replaced atomically, 0600 in a 0700
    folder: for a file another program reads (client.json, the desktop app's), never one in the
    credentials folder."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, staged = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as file:
            json.dump(data, file)
        os.replace(staged, path)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise


def read_private(path: Path) -> Any:
    """What `write_private` wrote at `path`. A plain file an Atlas from before sealing wrote is
    read as it is, until the engine's start seals it (`prime_credentials`). Raises
    FileNotFoundError, ValueError for a path outside the credentials folder or a file that isn't
    JSON, and CredentialsShut for one that won't open."""
    path = _in_credentials_folder(path)
    stored: object = json.loads(path.read_text())
    if _is_sealed(stored):
        return _opened(path, cast(dict[str, object], stored))
    return stored


def _in_credentials_folder(path: Path) -> Path:
    """`path` resolved, when it names a file directly in the profile's credentials folder; raises
    ValueError for any other path, before it is read or written."""
    folder = os.path.realpath(paths.credentials_dir())
    real = os.path.realpath(path)
    outside = ValueError(f"{path} isn't a file in the credentials folder")
    if not real.startswith(folder + os.sep):
        raise outside
    if os.path.dirname(real) != folder:
        raise outside
    return Path(real)


def check_sealing() -> None:
    """Raises CredentialsShut when no credentials file can be sealed here (no Vault key): checked
    before asking a provider for tokens that couldn't be kept, as a refresh voids the old ones."""
    _sealing_key()


def sealed_files() -> list[Path]:
    """The credentials folder's sealed files, which only the Vault key opens. Only reads; a file
    that can't be read or isn't JSON counts as none."""
    sealed: list[Path] = []
    for path in paths.credentials_dir().glob("*.json"):
        try:
            if _is_sealed(json.loads(path.read_text())):
                sealed.append(path)
        except (OSError, ValueError):
            continue
    return sealed


def _opens_if_sealed(path: Path) -> None:
    try:
        stored: object = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return
    if _is_sealed(stored):
        _opened(path, cast(dict[str, object], stored))


def _is_sealed(stored: object) -> bool:
    return isinstance(stored, dict) and "sealed" in stored


def _opened(path: Path, envelope: dict[str, object]) -> object:
    if envelope.get("v") != _SEALED_FORM:
        raise CredentialsShut(f"{path.name} is sealed in a form this Atlas doesn't know")
    plain = _unsealed(_sealing_key(), path, envelope)
    if plain is None:
        raise CredentialsShut(
            f"{path.name} won't open with {VAULT_KEY_NAME}: sealed with another key or under "
            "another name",
            said=_ANOTHER_KEY,
        )
    return json.loads(plain)


def _unsealed(key: bytes, path: Path, envelope: dict[str, object]) -> bytes | None:
    try:
        sealed = base64.urlsafe_b64decode(str(envelope.get("sealed", "")))
        return AESGCM(key).decrypt(sealed[:_NONCE], sealed[_NONCE:], _bound_to(path))
    except (binascii.Error, InvalidTag, ValueError):
        return None


def opens_with(path: Path, server_key: bytes) -> bool:
    """Whether the sealed file at `path` opens with the Vault's key `server_key`, as
    `read_private` would open it with that key. Only reads, and logs nothing."""
    try:
        stored: object = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    if not _is_sealed(stored):
        return False
    envelope = cast(dict[str, object], stored)
    if envelope.get("v") != _SEALED_FORM:
        return False
    return _unsealed(_credentials_key(server_key), path, envelope) is not None


def _bound_to(path: Path) -> bytes:
    """A sealed file opens only under its own name, so one connection's tokens can't stand in for
    another's."""
    return b"atlas-credentials:" + path.name.encode()


def vault_key_bytes(text: str) -> bytes | None:
    """ATLAS_VAULT_KEY's 32 bytes, or None for a value that isn't a key: not URL-safe base64 of
    32 bytes."""
    try:
        key = base64.urlsafe_b64decode(text.strip())
    except (binascii.Error, ValueError):
        return None
    return key if len(key) == 32 else None


def _sealing_key() -> bytes:
    """The credentials folder's key: derived from the Vault's key with a purpose of its own, so it
    is never the key any Vault entry is sealed with."""
    text = config.secret(VAULT_KEY_NAME)
    if not text:
        raise CredentialsShut(f"the key file has no {VAULT_KEY_NAME}")
    server_key = vault_key_bytes(text)
    if server_key is None:
        raise CredentialsShut(f"{VAULT_KEY_NAME} in the key file isn't a 32-byte key")
    return _credentials_key(server_key)


def _credentials_key(server_key: bytes) -> bytes:
    derive = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"atlas credentials")
    return derive.derive(server_key)


def load_tokens(connection_id: str) -> Tokens | None:
    try:
        stored = cast(dict[str, Any], read_private(_secret_file(connection_id)))
    except FileNotFoundError:
        return None
    remember(stored.get("access_token"))
    remember(stored.get("refresh_token"))
    identity = stored.get("account")
    account = None
    if identity is not None:
        workspace = identity.get("workspace")
        crm = identity.get("crm")
        account = Account(
            identity["address"],
            identity["name"],
            Workspace(**workspace) if workspace else None,
            identity.get("member", ""),
            CrmAccount(**crm) if crm else None,
            identity.get("team", ""),
        )
    return Tokens(
        access_token=stored["access_token"],
        refresh_token=stored["refresh_token"],
        expires_at=float(stored["expires_at"]) if stored["expires_at"] is not None else None,
        account=account,
        scopes=tuple(stored["scopes"]),
        api_domain=str(stored.get("api_domain", "")),
        client_id=stored.get("client_id", ""),
        company=str(stored.get("company", "")),
        organization=str(stored.get("organization", "")),
    )


def delete_tokens(connection_id: str) -> None:
    """Forget the connection's secret, its tokens or its key, and its refresh lock."""
    _secret_file(connection_id).unlink(missing_ok=True)
    with contextlib.suppress(PermissionError):
        (paths.credentials_dir() / f"{connection_id}.lock").unlink(missing_ok=True)


def _secret_file(connection_id: str) -> Path:
    return paths.credentials_dir() / f"{connection_id}.json"


def _credentials_folder() -> Path:
    folder = paths.credentials_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder
