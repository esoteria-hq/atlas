"""Keeps the Plan the gateway names on each request it forwards with the profile's token
(`bearer.named_plan`), so the profile's model calls, proactive work included, know whether they
may go out on Atlas's key (`store.model_keys.use`). Only a request carrying the profile's token
names a Plan, as only one names the Account (`api.sign_in_name`).
docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md"""

import sqlite3

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from atlas.api.auth import is_profile_token
from atlas.bearer import RunsOn, named_plan, presented_token
from atlas.store import model_keys


class RemembersPlan:
    """ASGI middleware. It checks the token itself, and writes only when the Plan differs from
    the last it kept."""

    def __init__(self, app: ASGIApp, database: sqlite3.Connection) -> None:
        self.app = app
        self._database = database
        self._kept: RunsOn | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            plan = named_plan(Headers(scope=scope))
            if plan is not None and plan != self._kept and is_profile_token(presented_token(scope)):
                model_keys.remember_plan(self._database, plan)
                self._kept = plan
        await self.app(scope, receive, send)
