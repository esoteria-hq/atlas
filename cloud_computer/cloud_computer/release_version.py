"""The Atlas release this service comes from, named on every HTTP answer so the engine can tell
which cloud computers it works with."""

from importlib.metadata import version

from starlette.types import ASGIApp, Message, Receive, Scope, Send

VERSION_HEADER = "x-atlas-cloud-computer-version"
VERSION = version("atlas-cloud-computer")


class NamesItsVersion:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def named(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message.get("headers", []),
                    (VERSION_HEADER.encode(), VERSION.encode()),
                ]
            await send(message)

        await self.app(scope, receive, named)
