"""Langfuse deletion reads every dataset-item page and survives an already deleted item."""

import asyncio
import json

import httpx

from atlas.integrations.langfuse import Langfuse
from atlas.langfuse_config import LangfuseSettings


def test_deleting_a_source_trace_deletes_all_dataset_items_across_pages() -> None:
    deleted: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            page = int(request.url.params.get("page", "1"))
            return httpx.Response(
                200,
                json={"data": [{"id": f"item-{page}"}], "meta": {"totalPages": 3}},
            )
        deleted.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={})

    async def erase() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            await Langfuse(
                LangfuseSettings("http://langfuse.test", "public", "secret"), http
            ).delete_dataset_items_from(["source"])

    asyncio.run(erase())

    assert deleted == ["item-1", "item-2", "item-3"]


def test_deletion_continues_when_an_item_was_already_deleted() -> None:
    deleted_traces: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "already-gone"}]})
        if request.url.path.endswith("already-gone"):
            return httpx.Response(404)
        deleted_traces.extend(json.loads(request.content)["traceIds"])
        return httpx.Response(200, json={})

    async def erase() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            langfuse = Langfuse(LangfuseSettings("http://langfuse.test", "public", "secret"), http)
            await langfuse.delete_dataset_items_from(["source"])
            await langfuse.delete_traces(["source"])

    asyncio.run(erase())

    assert deleted_traces == ["source"]
