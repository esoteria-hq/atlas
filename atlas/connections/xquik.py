"""Xquik's fixed public REST routes use private keys and per-attempt credit admission."""

from datetime import UTC, datetime, time, timedelta
from typing import Any

from atlas.connections.clients import Clients, ResearchLine
from atlas.integrations import xquik
from atlas.integrations.errors import ProviderError
from atlas.integrations.public_x import identifier, post, user


class Xquik:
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
            raise ValueError("Choose an Xquik public query within 512 characters.")
        if archive:
            raise ProviderError(
                "not_allowed", "Xquik coverage is not an official full-archive entitlement."
            )
        params: dict[str, str | int] = {"q": query, "limit": limit, "queryType": "Latest"}
        if cursor:
            params["cursor"] = cursor
        if start:
            params["sinceTime"] = start.astimezone(UTC).date().isoformat()
        if end:
            # Xquik bounds by whole UTC days and untilTime is exclusive: round the end up.
            until = end.astimezone(UTC)
            day = until.date() + timedelta(days=0 if until.time() == time() else 1)
            params["untilTime"] = day.isoformat()
        return await line.call(
            lambda key: line.research_call(
                "xquik_search",
                lambda: self._page(line, key, "x/tweets/search", params, limit),
                minimum_units=limit,
            )
        )

    async def _page(
        self, line: ResearchLine, key: str, path: str, params: dict[str, str | int], limit: int
    ) -> dict[str, Any]:
        return xquik.page(await xquik.request(line.http, key, path, params), limit)

    async def read(self, line: ResearchLine, kind: str, value: str) -> dict[str, Any]:
        value = identifier(value)
        if kind not in {"post", "user"}:
            raise ValueError("Choose an exact public post or user ID.")
        path = ("x/tweets/" if kind == "post" else "x/users/") + value

        async def request(key: str) -> dict[str, Any]:
            raw = await xquik.request(line.http, key, path, {})
            item = post(raw.get("tweet"), True) if kind == "post" else user(raw)
            if item["id"] != value:
                raise ProviderError("failed", "Xquik returned an inconsistent requested identity.")
            return {
                "item": item,
                "availability": "available",
                "coverage": "Public selected fields only.",
            }

        return await line.call(
            lambda key: line.research_call("xquik_" + kind, lambda: request(key))
        )

    async def timeline(
        self, line: ResearchLine, value: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        value = identifier(value)
        params: dict[str, str | int] = {"limit": limit, "includeParentTweet": "false"}
        if cursor:
            params["cursor"] = cursor
        return await line.call(
            lambda key: line.research_call(
                "xquik_timeline",
                lambda: self._page(line, key, "x/users/" + value + "/tweets", params, limit),
                minimum_units=limit,
            )
        )


CLIENTS = Clients(products={"xquik": "Xquik public research"}, public_x=Xquik())
