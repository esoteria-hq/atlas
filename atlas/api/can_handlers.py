"""What Atlas can start in a work area over /ws (ws.HANDLERS takes them from CAN_ANSWERS): the
starter table (`work_areas.STARTERS`), the pins in config.yaml (`work_area_pins`) and the chats
started with each start (`chat_areas.starters_last_used`)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from atlas import work_area_pins
from atlas.api.contracts.can import CanListParams, CanListResult, CanPinParams, CanStart
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import chat_areas
from atlas.work_areas import STARTERS, Starter, WorkArea

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def listing(connection: RpcConnection, params: CanListParams) -> CanListResult:
    return _starts(connection, params.area)


async def pin(connection: RpcConnection, params: CanPinParams) -> CanListResult:
    try:
        work_area_pins.pin(params.area, params.id)
    except work_area_pins.PinRefused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    return _starts(connection, params.area)


async def unpin(connection: RpcConnection, params: CanPinParams) -> CanListResult:
    work_area_pins.unpin(params.area, params.id)
    return _starts(connection, params.area)


def _day(added: str) -> float:
    day = date.fromisoformat(added)
    return datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()


def _start(starter: Starter, last_used_at: float | None, pinned: bool) -> CanStart:
    return CanStart(
        id=starter["id"],
        skill=starter["skill"],
        title=starter["title"],
        say=starter["say"],
        whole=starter["whole"],
        ends=starter.get("ends"),
        kind=starter["kind"],
        acts=starter["acts"],
        needs=starter.get("needs"),
        app=starter.get("app"),
        mark=starter.get("mark"),
        added_at=_day(starter["added_at"]),
        last_used_at=last_used_at,
        pinned=pinned,
    )


def _starts(connection: RpcConnection, area: WorkArea) -> CanListResult:
    pins = work_area_pins.pinned(area)
    used = chat_areas.starters_last_used(connection.database)
    mine = [starter for starter in STARTERS if starter["area"] == area]
    mine.sort(key=lambda one: pins.index(one["id"]) if one["id"] in pins else len(pins))
    return CanListResult(
        starts=[_start(one, used.get(one["id"]), one["id"] in pins) for one in mine]
    )


CAN_ANSWERS = (
    rpc(
        "can.list",
        listing,
        (
            "The area's starts, each with when it came to Atlas, when a chat was last started"
            " with it and whether the user pinned it; the pinned first, in the order pinned,"
            " then the table's order."
        ),
    ),
    rpc(
        "can.pin",
        pin,
        (
            "Pin a start on its area's page; one already pinned stays where it is. A fifth pin"
            " on an area, or a start the area doesn't offer, is refused (invalid params) and"
            " nothing changes."
        ),
    ),
    rpc("can.unpin", unpin, "Unpin a start from its area's page; one not pinned changes nothing."),
)
