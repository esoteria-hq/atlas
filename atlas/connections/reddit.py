"""Approved Reddit public reads use fresh OAuth and reserve each request before dispatch."""

from typing import Any

from atlas.connections.clients import Clients, ResearchLine
from atlas.integrations import reddit


class Reddit:
    async def read(self, line: ResearchLine, post: str, limit: int) -> dict[str, Any]:
        post = reddit.identifier(post)

        async def fetch(token: str) -> dict[str, Any]:
            raw = await reddit.request(
                line.http, token, "/comments/" + post, {"limit": limit, "depth": 5, "sort": "new"}
            )
            return reddit.discussion(raw, post, limit)

        return await line.call(
            lambda token: line.research_call("reddit_read", lambda: fetch(token))
        )

    async def search(
        self, line: ResearchLine, query: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        if not query.strip() or len(query) > 512:
            raise ValueError("Choose a Reddit query within 512 characters.")
        return await self.page(
            line,
            "/search",
            "reddit_search",
            {"q": query, "sort": "new", "type": "link"},
            limit,
            cursor,
        )

    async def subreddit(
        self, line: ResearchLine, name: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        return await self.page(
            line, "/r/" + reddit.subreddit(name) + "/new", "reddit_subreddit", {}, limit, cursor
        )

    async def page(
        self,
        line: ResearchLine,
        path: str,
        operation: str,
        params: dict[str, str | int],
        limit: int,
        cursor: str | None,
    ) -> dict[str, Any]:
        params = {**params, "limit": limit}
        if cursor:
            params["after"] = cursor

        async def fetch(token: str) -> dict[str, Any]:
            return reddit.listing(await reddit.request(line.http, token, path, params), limit)

        return await line.call(lambda token: line.research_call(operation, lambda: fetch(token)))


CLIENTS = Clients(products={"reddit": "Public discussions"}, reddit=Reddit())
