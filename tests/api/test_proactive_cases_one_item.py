"""Proof suite, one run per Open item and the Next check as a Wake-up
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md,
docs/adr/2026-11-15-one-run-per-open-item.md)."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from atlas.store import tasks
from atlas.store.db import connect
from tests.api.proactive_cases_rounds import at
from tests.api.rpc import Rpc
from tests.api.test_a_due_next_check_starts_a_wake_up import check_cards
from tests.api.test_one_run_per_open_item import an_item_citing, arrives, connected
from tests.api.test_rounds_close_the_day import strand
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, conversation
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.waits import quiet_for, until

type Body = dict[str, Any]

CHECK = "This run follows up Open item"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {
        "run_briefs": False,
        "observe_sources": True,
        "decider": FakeTypeSafe(yes={"buyer": 0.6}),
    }


def opening(body: Body) -> str:
    said = conversation(body)
    return str(said[0].get("content", "")) if said else ""


def is_check_of(item: str) -> Callable[[Body], bool]:
    return lambda body: CHECK in opening(body) and item in opening(body)


@dataclass(frozen=True)
class Starts:
    kind: Literal["email", "check"]
    thread: str = ""
    subject: str = ""


DANA = Starts("email", "dana-thread", "Pilot order form")
DOCUSIGN = Starts("email", "docusign-thread", "Completed: Northwind pilot order form")
DANA_AGAIN = Starts("email", "dana-thread", "Re: Pilot order form, one more question")
GLOBEX = Starts("email", "globex-thread", "Globex renewal quote")
ITS_CHECK = Starts("check")


@dataclass(frozen=True)
class OrderCase:
    id: str
    first: Starts
    second: Starts
    held: bool


ORDER_CASES = [
    OrderCase("an-email-and-a-docusign-change-on-one-item-in-turn", DANA, DOCUSIGN, True),
    OrderCase("two-emails-on-its-thread-run-one-after-the-other", DANA, DANA_AGAIN, True),
    OrderCase("a-due-next-check-while-its-wake-up-runs-is-held-then-runs", DANA, ITS_CHECK, True),
    OrderCase("an-email-while-the-items-next-check-runs-waits-for-it", ITS_CHECK, DANA, True),
    OrderCase("a-docusign-change-while-its-next-check-runs-waits", ITS_CHECK, DOCUSIGN, True),
    OrderCase("an-email-on-another-item-runs-beside-it", DANA, GLOBEX, False),
    OrderCase("an-email-on-another-item-runs-beside-its-next-check", ITS_CHECK, GLOBEX, False),
]  # fmt: skip


def _requests(fake: FakeOpenAI, matches: Callable[[Body], bool]) -> list[int]:
    return [n for n, body in enumerate(fake.requests) if matches(body)]


def _status(start: Starts, item: str) -> str | None:
    with closing(connect()) as database:
        if start.kind == "check":
            cards = check_cards(item)
            task = tasks.find(database, cards[-1].task_id) if cards else None
            return task.status if task else None
        row = database.execute(
            "SELECT t.status FROM proactive_observations o JOIN tasks t ON t.id=o.task_id "
            "WHERE json_extract(o.context_json,'$.message.thread_id')=? "
            "AND json_extract(o.context_json,'$.message.subject')=? "
            "ORDER BY o.received_at DESC,o.rowid DESC LIMIT 1",
            (start.thread, start.subject),
        ).fetchone()
    return str(row[0]) if row else None


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in ORDER_CASES])
def test_work_on_one_open_item_runs_one_at_a_time(
    case: OrderCase,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item_citing(account, DANA.thread, DOCUSIGN.thread)

    def of(start: Starts, besides: str = "") -> Callable[[Body], bool]:
        if start.kind == "check":
            return is_check_of(item)
        return lambda body: (
            start.subject in opening(body) and not (besides and besides in opening(body))
        )

    first, second = of(case.first, case.second.subject), of(case.second)
    working = Hold()
    fake_openai.reply(working, "The first change is read.", when=first)
    fake_openai.reply("The second change is read.", when=second)

    def begin(start: Starts) -> None:
        if start.kind == "check":
            strand(item, (clock() - timedelta(minutes=1)).timestamp())
        else:
            arrives(fake_google, clock, account, start.thread, start.subject)

    begin(case.first)
    working.wait_reached()
    try:
        begin(case.second)
        until(lambda: _status(case.second, item) is not None)
        if case.held:
            assert quiet_for(1, lambda: _requests(fake_openai, second))
            assert _status(case.second, item) == "ready"
        else:
            until(lambda: _requests(fake_openai, second))
    finally:
        working.release()

    until(lambda: _status(case.second, item) == _status(case.first, item) == "completed")
    if case.held:
        assert max(_requests(fake_openai, first)) < min(_requests(fake_openai, second))
