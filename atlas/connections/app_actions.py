"""An app's actions as one connection reaches them, kept an hour per connection."""

from dataclasses import dataclass

from atlas.connections.reach import Reach
from atlas.integrations.app_actions import AppAction

# Seconds a connection's actions are kept before they are read again.
KEPT_FOR = 3600.0


@dataclass(frozen=True)
class _Kept:
    read_at: float
    connected_at: float
    actions: tuple[AppAction, ...]


_KEPT: dict[str, _Kept] = {}


async def actions(reach: Reach) -> tuple[AppAction, ...]:
    """Kept for `KEPT_FOR` and until the next connect. Raises ProviderError, or httpx errors when
    the app doesn't answer; nothing is kept then."""
    now = reach.now()
    kept = _KEPT.get(reach.connection.id)
    if (
        kept is not None
        and kept.connected_at == reach.connection.connected_at
        and 0 <= now - kept.read_at < KEPT_FOR
    ):
        return kept.actions
    read = tuple(await reach.apps().actions(reach))
    _KEPT[reach.connection.id] = _Kept(now, reach.connection.connected_at, read)
    return read
