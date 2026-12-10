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
from atlas.api.contracts.registry_open_items import OPEN_ITEM_LIST, OPEN_ITEM_SEARCH
from atlas.api.method_answers import answered_by
from atlas.store import open_item_list, open_item_search
from atlas.store.open_items import Owner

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
    found = open_item_search.search(
        connection.database,
        params.query,
        limit=params.limit,
        include_closed=params.include_closed,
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
    answered_by(OPEN_ITEM_LIST, list_open_items),
    answered_by(OPEN_ITEM_SEARCH, _search_open_items),
)
