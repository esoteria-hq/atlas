"""YouTube project reads use existing connection lifecycle and quota admission on every attempt."""

from typing import Any

from atlas.connections.clients import Clients, QuotaLine
from atlas.integrations import youtube, youtube_comments


class YouTube:
    async def search(
        self, line: QuotaLine, query: str, kind: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        if kind not in {"video", "channel", "playlist"} or not query.strip() or len(query) > 1000:
            raise ValueError(
                "Choose video, channel or playlist and a query within 1000 characters."
            )
        return await line.call(
            lambda key: line.quota_call(
                "search", lambda: youtube.search(line.http, key, query, kind, limit, cursor)
            )
        )

    async def detail(self, line: QuotaLine, kind: str, value: str) -> dict[str, Any]:
        youtube.identifier(kind, value)
        return await line.call(
            lambda key: line.quota_call(
                "other", lambda: youtube.detail(line.http, key, kind, value)
            )
        )

    async def playlist(
        self, line: QuotaLine, value: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        youtube.identifier("playlist", value)
        return await line.call(
            lambda key: line.quota_call(
                "other", lambda: youtube.playlist(line.http, key, value, limit, cursor)
            )
        )

    async def comments(
        self, line: QuotaLine, video: str, parent: str | None, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        youtube.identifier("video", video)
        if parent:
            youtube.identifier("comment", parent)
        return await line.call(
            lambda key: line.quota_call(
                "other",
                lambda: youtube_comments.comments(line.http, key, video, parent, limit, cursor),
            )
        )


CLIENTS = Clients(products={"youtube": "YouTube Data API"}, youtube=YouTube())
