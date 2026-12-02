"""Clay's clients: Clay's own kind of work ("clay": one request to its public API with the rep's
key), and none of the kinds email, calendars, files, people and Slack go through."""

from typing import Any

from atlas.connections.clients import Clients, Line
from atlas.integrations import clay


class _Clay:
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
            lambda key: clay.request(http, key, method, path, params=params, body=body)
        )


CLIENTS = Clients(products={"clay": "Clay"}, clay=_Clay())
