"""Atlas mailboxes slow to get ready never wait silently, at the engine's socket with the fake
Instantly and the movable clock: still not all ready a day after Atlas bought them, Atlas tells the
rep once in the chat that bought them (no notification: no card waits on them), and keeps
looking until every one is ready, nothing sent from them meanwhile."""

import time
from collections.abc import Callable
from datetime import timedelta

import pytest

from atlas.integrations.blitz import KEY_NAME
from tests.api.rpc import Rpc
from tests.api.sales_quotes import Json, price_list, propose
from tests.api.test_ws_atlas_mailbox_campaigns import card_update, looked_again, states
from tests.api.test_ws_atlas_mailbox_renewals import notices
from tests.api.test_ws_atlas_mailboxes import FOR_SALE, MAILBOXES, give_workspace, pay
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

# What Atlas says once its mailboxes are still getting ready a day after it bought them.
SLOW = (
    "Your 6 Atlas mailboxes are taking longer than usual to get ready: 2 of 6 are ready a day"
    " after Atlas bought them. Atlas keeps checking, and nothing is sent from them until every one"
    " is ready."
)


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly) -> None:
    """Atlas's lookups and mailboxes are on; the Profile has its Atlas-supplied workspace, where
    Instantly has pre-warmed domains for sale."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list(mailboxes=True)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)


def said(rpc: Rpc, session_id: str) -> str:
    """The last thing said in the chat."""
    return str(rpc.call("session.history", {"session_id": session_id})["messages"][-1]["text"])


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline, "it never came about"
        time.sleep(0.05)


def test_mailboxes_not_ready_a_day_after_the_order_are_told_once_and_still_looked_at(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    fake_instantly.orders.getting_ready()
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    notices(rpc)
    fake_instantly.orders.ready("sam@reachacme.com", "alex@reachacme.com")

    looked_again(fake_instantly, clock)
    clock.now += timedelta(hours=23, minutes=57)
    looked_again(fake_instantly, clock)
    early = said(rpc, session_id)
    clock.now += timedelta(minutes=2)
    until(lambda: said(rpc, session_id) == SLOW)
    told = notices(rpc)
    looked_again(fake_instantly, clock)
    again = notices(rpc)

    assert early == "Your mailboxes are on their way."
    # Only a card that needs the rep notifies: this is said in the chat alone.
    assert told == []
    assert again == []
    assert sorted(states(rpc).values()) == ["ordered"] * 4 + ["ready"] * 2
    fake_instantly.orders.ready()
    looked_again(fake_instantly, clock)
    every = {"ready": 6, "of": 6}
    ready: Json = card_update(
        rpc, card["id"], lambda shown: shown["quote"]["mailboxes_ready"] == every
    )
    assert ready["status"] == "sent"
    assert said(rpc, session_id) == SLOW
