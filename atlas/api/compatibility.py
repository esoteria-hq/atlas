"""Desktop compatibility at the HTTP and WebSocket boundary, with recovery paths preserved and
what a browser reaches without the desktop (`auth.reached_without_the_desktop`) left alone.

The website is the server's own build (the gateway serves it and names its requests in a header
only the gateway sets, `atlas.gateway.credentials`), so it needs no desktop version."""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from atlas import __version__, config
from atlas.api.auth import reached_without_the_desktop
from atlas.api.contracts.compatibility import (
    CLIENT_VERSION_HEADER,
    CLIENT_VERSION_SUBPROTOCOL,
    Compatibility,
)
from atlas.bearer import named_device, refuse
from atlas.desktop_version import stable_version
from atlas.release import release_build

_RECOVERY = frozenset({"/health", "/client/compatibility"})


def compatibility() -> Compatibility:
    return Compatibility(
        min_version=config.minimum_desktop_version(), version=__version__, build=release_build()
    )


class RequireDesktopVersion:
    """Refuse unsupported or unversioned desktops when a floor is set; token checks run first."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] in ("http", "websocket")
            and scope["path"] not in _RECOVERY
            and not reached_without_the_desktop(scope)
            and not _from_the_website(scope)
        ):
            minimum = config.minimum_desktop_version()
            current = _presented_version(scope)
            try:
                supported = current is not None and stable_version(current) >= stable_version(
                    minimum
                )
            except ValueError:
                supported = False
            if minimum != "0.0.0" and not supported:
                await refuse(scope, receive, send, 426, {"X-Atlas-Min-Client-Version": minimum})
                return
        await self.app(scope, receive, send)


def _from_the_website(scope: Scope) -> bool:
    return named_device(Headers(scope=scope), "website") is not None


def _presented_version(scope: Scope) -> str | None:
    for name, value in scope.get("headers", []):
        if name == CLIENT_VERSION_HEADER.encode():
            return value.decode("latin-1")
    return next(
        (
            value.removeprefix(CLIENT_VERSION_SUBPROTOCOL)
            for value in scope.get("subprotocols", [])
            if value.startswith(CLIENT_VERSION_SUBPROTOCOL)
        ),
        None,
    )
