"""Where the user finds one of a Mac's apps in Atlas, for the words Atlas says to them: its own tile
on the Connectors page under Add an app (`desktop/src/renderer/api/local-connectors.ts`). Connectors
has no "On this Mac" section. A leaf, so the devices, the tools and the harness all say it alike."""


def mac_app_tile(app: str) -> str:
    """Where the Mac's `app` ("Apps", "Commands") is switched on, as Connectors shows it."""
    return f"Connectors, Add an app, the {app} tile"
