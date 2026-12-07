"""`open_item.list`: the open items Operations' `Open` draws, read from the store."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from atlas.api.contracts.open_items import OpenItemListParams, OpenItemListResult, OpenItemView
from atlas.api.contracts.registry_open_items import OPEN_ITEM_LIST
from atlas.api.method_answers import answered_by
from atlas.store import open_item_list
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


OPEN_ITEM_ANSWERS = (answered_by(OPEN_ITEM_LIST, list_open_items),)
