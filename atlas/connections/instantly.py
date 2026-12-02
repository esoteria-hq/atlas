"""Instantly's clients: Instantly's own kind of work ("instantly": one request to its API v2 with
the rep's key, kept within Instantly's limits), and none of the kinds email, calendars, files,
people and Slack go through."""

from typing import Any

from atlas.connections.clients import Clients, Line
from atlas.integrations import instantly


class _Instantly:
    async def request(
        self,
        line: Line,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        http = line.http
        return await line.call(
            lambda key: instantly.request(http, key, method, path, params=params, body=body)
        )


CLIENTS = Clients(products={"instantly": "Instantly"}, instantly=_Instantly())
