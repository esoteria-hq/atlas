"""Selected official X reads reserve a finite resource ceiling on every attempt."""

from datetime import UTC, datetime
from typing import Any

from atlas.connections.clients import Clients, ResearchLine
from atlas.integrations import public_x
from atlas.integrations.errors import ProviderError

FIELDS = (
    "author_id,created_at,conversation_id,referenced_tweets,edit_history_tweet_ids,public_metrics"
)


RECENT_DAYS = 7


class PublicX:
    """A page under X's minimum size is read whole: the rest of a page X counted can't be
    reached again by its next_token."""

    async def search(
        self,
        line: ResearchLine,
        query: str,
        limit: int,
        cursor: str | None,
        archive: bool,
        start: datetime | None,
        end: datetime | None,
    ) -> dict[str, Any]:
        if not query.strip() or len(query) > 512:
            raise ValueError("Choose an X query within 512 characters.")
        entitlement = "archive" if archive else "recent"
        if line.settings.get(entitlement) != "yes":
            raise ProviderError(
                "not_allowed", "This app has no selected " + entitlement + " search entitlement."
            )
        if start and not archive and start.timestamp() < line.now() - RECENT_DAYS * 86400:
            raise ValueError(
                f"X's recent search reaches back {RECENT_DAYS} days only; choose a start_time "
                f"within the last {RECENT_DAYS} days, or search the archive."
            )
        size = max(10, limit)
        params: dict[str, str | int] = {"query": query, "max_results": size, "tweet.fields": FIELDS}
        if cursor:
            params["next_token"] = cursor
        for name, value in (("start_time", start), ("end_time", end)):
            if value:
                params[name] = value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return await line.call(
            lambda key: line.research_call(
                "x_official_search",
                lambda: self._search(
                    line, key, "tweets/search/" + ("all" if archive else "recent"), params, size
                ),
                minimum_units=size,
            )
        )

    async def _search(
        self, line: ResearchLine, key: str, path: str, params: dict[str, str | int], limit: int
    ) -> dict[str, Any]:
        return public_x.page(await public_x.official(line.http, key, path, params), limit)

    async def read(self, line: ResearchLine, kind: str, value: str) -> dict[str, Any]:
        value = public_x.identifier(value)
        if kind not in {"post", "user"}:
            raise ValueError("Choose a public post or user.")
        path = ("tweets/" if kind == "post" else "users/") + value
        fields: dict[str, str | int] = (
            {"tweet.fields": FIELDS}
            if kind == "post"
            else {"user.fields": "created_at,description,public_metrics,protected,verified"}
        )

        async def request(key: str) -> dict[str, Any]:
            raw = await public_x.official(line.http, key, path, fields)
            if not raw.get("data"):
                return {
                    "item": None,
                    "availability": "unavailable",
                    "coverage": (
                        "Deleted, protected or inaccessible public item; cause is not proven."
                    ),
                }
            item = public_x.post(raw["data"]) if kind == "post" else public_x.user(raw["data"])
            if item["id"] != value:
                raise ProviderError("failed", "X returned an inconsistent requested identity.")
            return {"item": item, "availability": "available"}

        return await line.call(
            lambda key: line.research_call("x_official_" + kind, lambda: request(key))
        )

    async def timeline(
        self, line: ResearchLine, value: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        value = public_x.identifier(value)
        size = max(5, limit)
        params: dict[str, str | int] = {"max_results": size, "tweet.fields": FIELDS}
        if cursor:
            params["pagination_token"] = cursor
        return await line.call(
            lambda key: line.research_call(
                "x_official_timeline",
                lambda: self._search(line, key, "users/" + value + "/tweets", params, size),
                minimum_units=size,
            )
        )


CLIENTS = Clients(products={"x_official": "X official public research"}, public_x=PublicX())
