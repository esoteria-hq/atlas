"""The user's own app with a vendor: the client ID and secret of an OAuth app the user registered
in their own account, for a native connector Esoteria's client isn't set up for (a Self-hosted
Atlas). One 0600 file per provider in the profile's credentials folder, written like a
connection's tokens (`tokens.write_private`); the secret never leaves it but for the vendor's
token requests, and is remembered as a credential so nothing shows it."""

import logging
from dataclasses import dataclass

from atlas import paths
from atlas.credential_values import remember
from atlas.integrations.tokens import CredentialsShut, read_private, write_private

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OwnApp:
    provider: str
    client_id: str
    client_secret: str


def load(provider: str) -> OwnApp | None:
    """The own app kept for `provider`; None when none is, or its file can't be read."""
    try:
        stored = read_private(paths.own_app(provider))
        client_id, client_secret = str(stored["client_id"]), str(stored["client_secret"])
    except FileNotFoundError:
        return None
    except CredentialsShut:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("the own app kept for %s can't be read", provider)
        return None
    remember(client_secret)
    return OwnApp(provider, client_id, client_secret)


def save(own: OwnApp) -> None:
    """Keep `own`, replacing any own app kept for its provider."""
    remember(own.client_secret)
    write_private(
        paths.own_app(own.provider),
        {"client_id": own.client_id, "client_secret": own.client_secret},
    )


def remove(provider: str) -> None:
    paths.own_app(provider).unlink(missing_ok=True)
