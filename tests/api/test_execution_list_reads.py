"""Reading the card list (execution.list, which the desktop reads every second) reads the
profile's tasks, answers and published files, the cards' money, and opens the Rolodex, once,
however many cards it shows (live 2026-10-26: a list of 119 cards over 4,100 tasks read the task
table once per card, ~20 s each time, and the engine was too busy to finish connecting to Google;
ESO-185: the money read once per card was a third of a look at 200 cards)."""

import uuid
from collections.abc import Callable
from contextlib import closing
from contextvars import ContextVar
from typing import Any

import pytest
from pydantic import BaseModel

from atlas.api import ws
from atlas.store import financial, published_files, rolodex_page_index, sessions, tasks
from atlas.store.db import connect, transaction
from atlas.store.rolodex_pages import Change, write
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
updated: 2026-10-23
---

Uncertainties: none.
"""


def a_result_card(now: float, title: str) -> str:
    """An Atlas card whose own work finished with a result to know, on Home since `now`."""
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Look into it",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,shown_at) VALUES(?,NULL,?,?,'event','obs',1,?,?)",
            (task.id, title, now, "Something to know.", now),
        )
        tasks.finish(database, task, "completed", now=now, result="Told the rep.")
    return task.id


def counted(
    monkeypatch: pytest.MonkeyPatch, module: Any, name: str, in_request: ContextVar[bool]
) -> list[int]:
    """Reads attributable to this RPC request; background loops keep their own context."""
    calls = [0]
    real: Callable[..., Any] = getattr(module, name)

    def counting(*args: Any, **kwargs: Any) -> Any:
        if in_request.get():
            calls[0] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, counting)
    return calls


def test_the_card_list_reads_the_whole_profile_once_however_many_cards_it_shows(
    rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = clock().timestamp()
    in_request = ContextVar("execution.list", default=False)
    handler = ws.HANDLERS["execution.list"]

    async def request(connection: ws.RpcConnection, params: Any) -> BaseModel:
        token = in_request.set(True)
        try:
            return await handler(connection, params)
        finally:
            in_request.reset(token)

    monkeypatch.setitem(ws.HANDLERS, "execution.list", request)
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    for number in range(2):
        a_result_card(now - number, f"Result {number}")
    task_reads = counted(monkeypatch, tasks, "list_tasks", in_request)
    file_reads = counted(monkeypatch, published_files, "list_files", in_request)
    # Opening the Rolodex is a lock, a git read and a commit: live, a list of 145 cards opened it
    # 365 times (naming people, deals, the people a card reaches), ~6 s of an 8 s list.
    rolodex_reads = counted(monkeypatch, rolodex_page_index, "open_index", in_request)
    money_reads = counted(monkeypatch, financial, "views", in_request)

    assert len(rpc.call("execution.list")["cards"]) == 2
    few = task_reads[0], file_reads[0], rolodex_reads[0], money_reads[0]
    assert few == (1, 1, 1, 1)
    for number in range(2, 30):
        a_result_card(now - number, f"Result {number}")
    task_reads[0] = file_reads[0] = rolodex_reads[0] = money_reads[0] = 0

    assert len(rpc.call("execution.list")["cards"]) == 30
    assert (task_reads[0], file_reads[0], rolodex_reads[0], money_reads[0]) == few
