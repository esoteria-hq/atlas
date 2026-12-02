"""A connection's secret, its OAuth tokens or the key the rep pasted: one JSON file per connection
in the profile's credentials folder, and the lock beside it that one process at a time holds to
refresh them.

Each file is written whole and replaced atomically, created 0600 inside a 0700 folder, so only
the profile's own user can read it (`write_private`, which a profile's own sign-in registrations
are kept by too). Secrets are never put in the database, logs or the wire.
"""

import fcntl
import json
import logging
import os
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.credential_values import remember
from atlas.crm_account import CrmAccount
from atlas.integrations.oauth_account import Account
from atlas.workspace import Workspace

logger = logging.getLogger(__name__)


def prime_credentials() -> None:
    """Register saved secrets before old history or unrelated tools can reach a model.

    Unreadable/corrupt unused registrations stay unusable through their normal loader; never
    log their text. Read only the private transport's known fields, not account metadata.
    """
    folder = paths.credentials_dir()
    fields = ("access_token", "refresh_token", "key", "client_secret")
    for path in folder.glob("*.json"):
        try:
            stored: object = json.loads(path.read_text())
        except (OSError, ValueError):
            logger.warning("An unused private credential registration could not be loaded.")
            continue
        if isinstance(stored, dict):
            data = cast(dict[str, object], stored)
            for field in fields:
                value = data.get(field)
                if isinstance(value, str):
                    remember(value)
            secrets = data.get("secrets")
            if isinstance(secrets, dict):
                for value in cast(dict[str, object], secrets).values():
                    if isinstance(value, str):
                        remember(value)
    for path in folder.glob("*.key"):
        try:
            remember(path.read_text().strip())
        except (OSError, ValueError):
            logger.warning("An unused private credential key could not be loaded.")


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
        self._held: int | None = None

    def take(self) -> bool:
        """Hold the lock if no other process does; whether it is now held. Never waits."""
        _credentials_folder()
        held = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(held)
            return False
        self._held = held
        return True

    def release(self) -> None:
        if self._held is not None:
            os.close(self._held)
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
        stored = json.loads(_secret_file(connection_id).read_text())
    except FileNotFoundError:
        return None
    key = stored.get("key")
    remember(key if isinstance(key, str) else None)
    return key if isinstance(key, str) else None


def load_key_secrets(connection_id: str) -> dict[str, str]:
    """Keep secondary credentials in the private key file, separate from connection settings."""
    try:
        stored = json.loads(_secret_file(connection_id).read_text()).get("secrets", {})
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
    """`data` as JSON at `path` in the credentials folder, written whole and replaced atomically,
    readable by the profile's own user only. Each write stages its own file, so two at once never
    mix: the last to land is what is read."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, staged = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as file:
            json.dump(data, file)
        os.replace(staged, path)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise


def load_tokens(connection_id: str) -> Tokens | None:
    try:
        stored = json.loads(_secret_file(connection_id).read_text())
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
    (paths.credentials_dir() / f"{connection_id}.lock").unlink(missing_ok=True)


def _secret_file(connection_id: str) -> Path:
    return paths.credentials_dir() / f"{connection_id}.json"


def _credentials_folder() -> Path:
    folder = paths.credentials_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder
