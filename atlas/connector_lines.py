"""Each connector's tile line, what it is for, by provider id: a native connector's from its entry
(`atlas.native_connectors`), an app of the apps table's its entry's `what`. Shared by the
Connectors page (`atlas.api.connectors`) and AskToConnect's search, which the import rules keep
apart, so it imports nothing of Atlas but the two tables."""

from atlas import apps
from atlas.native_connectors import native_connector


def tile_line(provider: str) -> str:
    """The tile's one line for `provider`, "" for one with no tile (Custom MCP)."""
    connector = native_connector(provider)
    if connector is not None:
        return connector.tile.line if connector.tile else ""
    app = apps.app_named(provider)
    return app.what if app else ""
