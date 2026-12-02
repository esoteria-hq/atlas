"""Proof suite, one run per Open item and the Next check as a Wake-up: however Atlas's own work on
one item starts (an email, a DocuSign email, its Next check), the second waits at pickup while the
first runs and starts after it, and work on another item runs beside it
(docs/adr/2026-11-15-one-run-per-open-item.md). A due Next check starts a Wake-up only while
checks take less than a quarter of the places; proactivity off holds it and an item closed
meanwhile lets it go; its authority is whose item it is
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.harness import task_authority
from atlas.store import execution_cards, tasks
from atlas.store.db import connect
from tests.api.proactive_cases_rounds import an_item, at, change_item, item_now, nothing_running
from tests.api.rpc import Rpc
from tests.api.test_a_due_next_check_starts_a_wake_up import check_cards, check_rows, tracked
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
    # Night in UTC, so the engine's first pass has no round or brief to do.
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


# One run per Open item, however the work starts.


@dataclass(frozen=True)
class Starts:
    """Work on the item: an email on a thread, or the item's Next check coming due."""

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
    # Whether the second waits at pickup while the first runs.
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
    """The status of the latest task `start` began, None before it is admitted: an email's by its
    own subject, since another email on its thread may have started one already."""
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

    # The second email's first look reads the whole thread, the first email in it.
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


# A quarter of the places.


@pytest.mark.parametrize(("places", "at_once"), [(8, 2), (4, 1), (12, 3)])
def test_next_checks_never_take_more_than_a_quarter_of_the_places(
    places: int, at_once: int, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    kept = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(kept + f"execution:\n  active_tasks: {places}\n")
    items = [an_item(f"due-{n}", f"Deal {n} waits on its contract.") for n in range(at_once + 2)]
    holds = {item: Hold() for item in items}
    # Due a minute ago, so the clock stays put: a move past a running check's lease (60 s) would
    # stop it and free its place.
    for item, hold in holds.items():
        fake_openai.reply(hold, "Nothing changed.", when=is_check_of(item))
        strand(item, (clock() - timedelta(minutes=1)).timestamp())

    def begun() -> list[str]:
        return [i for i in items if any(is_check_of(i)(b) for b in fake_openai.requests)]

    try:
        until(lambda: len(begun()) == at_once)
        assert quiet_for(0.75, lambda: len(begun()) > at_once)
        # No row is written for the rest until there is room.
        assert sum(bool(check_rows(i)) for i in items) == at_once
    finally:
        for hold in holds.values():
            hold.release()
    until(lambda: len(begun()) == len(items) and nothing_running(rpc))


# Proactivity off, and the item closed while its Next check waits.


@pytest.mark.parametrize("meanwhile", ["nothing", "closed", "paused"])
def test_proactivity_off_holds_a_due_next_check_until_it_is_on(
    meanwhile: str, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    item = an_item("acme", "Acme's deal waits on its contract.")
    kept = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(kept + "proactivity:\n  enabled: false\n")
    fake_openai.reply("Nothing changed.", when=is_check_of(item))
    due = clock().timestamp()
    strand(item, due)

    clock.now += timedelta(minutes=1)
    until(lambda: check_rows(item))
    assert quiet_for(0.75, lambda: any(is_check_of(item)(b) for b in fake_openai.requests))
    assert item_now(item).check_at == due
    if meanwhile != "nothing":
        change_item(item, meanwhile)
    paths.config_file().write_text(kept)

    if meanwhile == "nothing":
        until(lambda: any(is_check_of(item)(b) for b in fake_openai.requests))
        until(lambda: nothing_running(rpc))
        assert item_now(item).check_at is None
    else:
        until(lambda: nothing_running(rpc))
        assert quiet_for(0.75, lambda: any(is_check_of(item)(b) for b in fake_openai.requests))


# Whose authority a Next check carries.


@pytest.mark.parametrize("whose", ["the-users-ask", "atlas-own"])
def test_a_next_check_carries_the_authority_of_whose_item_it_is(
    whose: str, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    due = clock().timestamp() + 60
    if whose == "the-users-ask":
        item = tracked(fake_openai, rpc, "acme", due)
    else:
        item = an_item("acme", "Acme's deal waits on its contract.")
        strand(item, due)
    fake_openai.reply("Nothing changed.", when=is_check_of(item))

    clock.now += timedelta(minutes=2)
    until(lambda: check_cards(item) and nothing_running(rpc))

    [check] = check_cards(item)
    with closing(connect()) as database:
        task = tasks.find(database, check.task_id)
        assert task is not None
        authority = task_authority.of(database, task)
        own = execution_cards.atlas_initiated(database, check.task_id)
    if whose == "the-users-ask":
        assert authority.origin == "task_continuation"
        assert any("Track this outcome" in d.text for d in authority.user_directions)
        assert not own
    else:
        assert not authority.user_directions
        assert own
