"""Apollo's clients: Apollo's own kind of work ("apollo": calling one tool on Atlas's allow-list
on Apollo's MCP server, as the rep), and none of the kinds email, calendars, files, people and
Slack go through."""

from typing import Any

from atlas.connections.clients import Clients, Line
from atlas.integrations import apollo
from atlas.integrations.apollo import ApolloTool


class _Apollo:
    async def call(self, line: Line, tool: ApolloTool, arguments: dict[str, Any]) -> dict[str, Any]:
        http = line.http
        return await line.call(lambda token: apollo.call(http, token, tool, arguments))


CLIENTS = Clients(products={"apollo": "Apollo"}, apollo=_Apollo())
