"""Keeps the name of the Account the user signed in to Atlas with, which the gateway names on each
request it forwards with the profile's token (`bearer.named_account`), as the profile's sign-in
name (`store.sign_in_name`), so Atlas names the user by it, proactive work included, until they type
their own (`store.users_name`). Only a request carrying the profile's token names anyone: one that
comes without it (a sign-in's return, an admin link, a share, an event delivery) names no one.
docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md"""

import sqlite3

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from atlas.api.auth import is_profile_token
from atlas.bearer import named_account, presented_token
from atlas.store import sign_in_name


class RemembersSignInName:
    """ASGI middleware. It checks the token itself, so it holds wherever it sits among the others,
    and only when the name differs from the last it kept, which is when it writes."""

    def __init__(self, app: ASGIApp, database: sqlite3.Connection) -> None:
        self.app = app
        self._database = database
        self._kept: str | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            name = named_account(Headers(scope=scope))
            if name is not None and name != self._kept and is_profile_token(presented_token(scope)):
                sign_in_name.remember(self._database, name)
                self._kept = name
        await self.app(scope, receive, send)
