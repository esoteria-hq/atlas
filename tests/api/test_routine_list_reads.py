"""Reading the Routines page (routine.list, which the desktop reads as it connects and the page
changes read every few seconds) works out the month's money once, however many routines it shows
(live 2026-11-18: a test profile worked it all out again for each routine, and its engine froze
about three minutes at a time, every time the desktop connected)."""

import json
from collections.abc import Callable
from contextlib import closing
from contextvars import ContextVar
from typing import Any

import pytest
from pydantic import BaseModel

from atlas.api import ws
from atlas.store import routine_money, routines
from atlas.store.db import connect
from tests.api.rpc import Rpc


def a_routine(name: str) -> None:
    with closing(connect()) as database:
        routines.save(
            database,
            routine_id=name,
            name=name.title(),
            instruction=f"Check {name} each morning.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=1_900_000_000.0,
            now=0,
            trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * *"}),
        )


def counted(monkeypatch: pytest.MonkeyPatch, in_request: ContextVar[bool]) -> list[int]:
    """Workings-out of the month's money in this request; the page changes keep their own."""
    calls = [0]
    real: Callable[..., Any] = routine_money.of_month

    def counting(*args: Any, **kwargs: Any) -> Any:
        if in_request.get():
            calls[0] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(routine_money, "of_month", counting)
    return calls


def test_the_routines_page_works_out_the_money_once_however_many_routines_it_shows(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_request = ContextVar("routine.list", default=False)
    handler = ws.HANDLERS["routine.list"]

    async def request(connection: ws.RpcConnection, params: Any) -> BaseModel:
        token = in_request.set(True)
        try:
            return await handler(connection, params)
        finally:
            in_request.reset(token)

    monkeypatch.setitem(ws.HANDLERS, "routine.list", request)
    a_routine("pipeline")
    workings = counted(monkeypatch, in_request)

    listed = rpc.call("routine.list")["routines"]
    assert "pipeline" in {routine["id"] for routine in listed}
    once = workings[0]
    for name in ("renewals", "invoices", "hiring", "churn", "webinars"):
        a_routine(name)
    workings[0] = 0

    listed = rpc.call("routine.list")["routines"]
    assert {"pipeline", "renewals", "webinars"} <= {routine["id"] for routine in listed}
    assert workings[0] == once == 1
