"""On-demand Notion page operations through the connection's fresh-token and retry boundary."""

from typing import Any
from urllib.parse import urlencode

from atlas.connections.clients import Clients, Line
from atlas.integrations import notion_api
from atlas.integrations.json_shapes import json_object


class _Notion:
    async def search(
        self, line: Line, query: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"query": query, "page_size": limit}
        if cursor:
            body["start_cursor"] = cursor
        answer = await line.call(
            lambda token: notion_api.request(line.http, token, "POST", "search", body)
        )
        items: list[dict[str, Any]] = []
        for item in answer.get("results", []):
            page = json_object(item)
            title = page.get("title", [])
            for value in json_object(page.get("properties")).values():
                prop = json_object(value)
                if prop.get("type") == "title":
                    title = prop.get("title", [])
                    break
            items.append(
                {
                    "id": page.get("id"),
                    "kind": page.get("object"),
                    "title": "".join(
                        str(
                            json_object(part).get("plain_text")
                            or json_object(json_object(part).get("text")).get("content")
                            or ""
                        )
                        for part in title
                    ),
                    "url": page.get("url"),
                }
            )
        return {
            "items": items,
            "next_cursor": answer.get("next_cursor"),
            "more": bool(answer.get("has_more")),
            "message": "Notion searches page and data-source titles, not their body text.",
        }

    async def read(self, line: Line, page: str) -> dict[str, Any]:
        path = f"pages/{notion_api.item_id(page)}/markdown"
        return await line.call(lambda token: notion_api.request(line.http, token, "GET", path))

    async def title(self, line: Line, page: str) -> str:
        """The page's title, from its own read; empty when it has none."""
        path = f"pages/{notion_api.item_id(page)}"
        answer = await line.call(lambda token: notion_api.request(line.http, token, "GET", path))
        for value in json_object(answer.get("properties")).values():
            prop = json_object(value)
            if prop.get("type") == "title":
                return "".join(
                    str(
                        json_object(part).get("plain_text")
                        or json_object(json_object(part).get("text")).get("content")
                    )
                    for part in prop.get("title", [])
                ).strip()
        return ""

    async def blocks(self, line: Line, block: str, cursor: str | None) -> dict[str, Any]:
        path = f"blocks/{notion_api.item_id(block)}/children?page_size=100"
        if cursor:
            path += "&" + urlencode({"start_cursor": cursor})
        return await line.call(lambda token: notion_api.request(line.http, token, "GET", path))

    async def query(self, line: Line, source: str, body: dict[str, Any]) -> dict[str, Any]:
        path = f"data_sources/{notion_api.item_id(source)}/query"
        return await line.call(
            lambda token: notion_api.request(line.http, token, "POST", path, body)
        )

    async def create(self, line: Line, parent: str, title: str, markdown: str) -> dict[str, Any]:
        body = {
            "parent": {"type": "page_id", "page_id": notion_api.item_id(parent)},
            "properties": {
                "title": {"type": "title", "title": [{"type": "text", "text": {"content": title}}]}
            },
            "markdown": markdown,
        }
        return await line.call(
            lambda token: notion_api.request(line.http, token, "POST", "pages", body, writing=True)
        )

    async def edit(self, line: Line, page: str, old: str, new: str) -> dict[str, Any]:
        path = f"pages/{notion_api.item_id(page)}/markdown"
        body = {
            "type": "update_content",
            "update_content": {"content_updates": [{"old_str": old, "new_str": new}]},
        }
        return await line.call(
            lambda token: notion_api.request(line.http, token, "PATCH", path, body, writing=True)
        )

    async def append(self, line: Line, page: str, markdown: str) -> dict[str, Any]:
        path = f"pages/{notion_api.item_id(page)}/markdown"
        body = {
            "type": "insert_content",
            "insert_content": {"content": markdown, "position": {"type": "end"}},
        }
        return await line.call(
            lambda token: notion_api.request(line.http, token, "PATCH", path, body, writing=True)
        )


CLIENTS = Clients(products={"notion": "Notion"}, notion=_Notion())
