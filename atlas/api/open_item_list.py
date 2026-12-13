"""`open_item.list`: the open items Operations' `Open` draws, read from the store."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from atlas.api.contracts.open_items import (
    OpenItemListParams,
    OpenItemListResult,
    OpenItemSearchHit,
    OpenItemSearchParams,
    OpenItemSearchResult,
    OpenItemView,
)
from atlas.api.method_answers import rpc
from atlas.store import open_item_list, open_item_search
from atlas.store.open_items import Owner
from atlas.tools.second_items import active_embedder

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def list_open_items(
    connection: RpcConnection, params: OpenItemListParams
) -> OpenItemListResult:
    listed, total = open_item_list.page(
        connection.database, area=params.area, offset=params.offset, limit=params.limit
    )
    end = params.offset + params.limit
    return OpenItemListResult(
        items=[_view(one) for one in listed],
        total=total,
        next_offset=end if end < total else None,
    )


async def _search_open_items(
    connection: RpcConnection, params: OpenItemSearchParams
) -> OpenItemSearchResult:
    embedder, model_name = active_embedder()
    found = open_item_search.search(
        connection.database,
        params.query,
        limit=params.limit,
        include_closed=params.include_closed,
        embedder=embedder,
        model_name=model_name,
    )
    described = {
        one.item.id: one
        for one in open_item_list.describe(connection.database, [h.item for h in found])
    }
    return OpenItemSearchResult(
        hits=[
            OpenItemSearchHit(
                item=_view(described[hit.item.id]),
                score=hit.score,
                matched_by=hit.matched_by,
            )
            for hit in found
        ]
    )


def _view(one: open_item_list.Listed) -> OpenItemView:
    item = one.item
    return OpenItemView(
        id=item.id,
        heading=item.text,
        whose_move=cast(Owner, item.waiting_on),
        people=json.loads(item.people_json),
        since=item.created_at,
        deadline=item.deadline,
        next_check=item.check_at if item.monitoring == "active" else None,
        area=one.area,
        session_id=one.session_id,
    )


OPEN_ITEM_ANSWERS = (
    rpc(
        "open_item.list",
        list_open_items,
        (
            "The open items, read-only: each one's heading, whose move it is, since when, its"
            " deadline, its next check, its people, the work area of the task that started it"
            " and the chat that task is for. The user's moves first, then the nearest deadline,"
            " then the oldest; paged, and with an area, only that area's."
        ),
    ),
    rpc(
        "open_item.search",
        _search_open_items,
        (
            "Search open items by hybrid semantic and lexical relevance so paraphrased lookups "
            "find them."
        ),
    ),
)
