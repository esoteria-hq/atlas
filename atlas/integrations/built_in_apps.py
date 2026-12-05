"""The IDs of Esoteria's desktop apps this Atlas holds (`BuiltInApp`): from its environment, where
the installer's key file put them as the engine started, else from the key file itself, where the
signed Mac app's offer kept them since
(docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md). The key
file is read again at each ask, so an engine whose service doesn't load it into its environment
(Docker) has them all the same. Each value read or offered is remembered as a secret, so the logs
redact it."""

from collections.abc import Mapping

from atlas import config, key_file
from atlas.credential_values import remember
from atlas.native_connectors import NATIVE_CONNECTORS

# Every key file name a desktop app's ID goes under, in the connectors' order.
NAMES = tuple(
    name
    for connector in NATIVE_CONNECTORS
    if connector.built_in is not None
    for name in (connector.built_in.client_id, connector.built_in.client_secret)
    if name is not None
)


def clients() -> dict[str, tuple[str, str]]:
    """The client ID and secret ("" for a public client) of each of Esoteria's desktop apps this
    Atlas holds every name of, by its connector."""
    held = _held()
    found: dict[str, tuple[str, str]] = {}
    for connector in NATIVE_CONNECTORS:
        built_in = connector.built_in
        if built_in is None:
            continue
        client_id = held.get(built_in.client_id)
        secret = held.get(built_in.client_secret) if built_in.client_secret else ""
        if client_id and secret is not None:
            found[connector.id] = (client_id, secret)
    return found


def keep(offered: Mapping[str, str]) -> list[str]:
    """Keep in the key file each of `offered`'s IDs, by name, that this Atlas doesn't hold yet,
    never replacing one; the names kept."""
    for value in offered.values():
        remember(value)
    held = _held()
    new = {name: value for name, value in offered.items() if name in NAMES and name not in held}
    if new:
        key_file.replace(new, new)
    return list(new)


def _held() -> dict[str, str]:
    written = key_file.values(NAMES)
    for value in written.values():
        remember(value)
    return {
        name: value for name in NAMES if (value := config.secret(name) or written.get(name, ""))
    }
