"""A Sales quote's money and the Atlas mailboxes it bought outlive the chat it was paid in, at the
engine's socket with the fake Blitz, the fake Instantly and the movable clock: deleting the chat
mid-work settles its quote as Stop does, keeping what was charged and releasing the rest, and its
lookups still count toward the rep's share; an order whose answer was lost is still found,
charged and settled; and the mailboxes still get their renewal quote and end, in a chat Atlas
starts for them, the renewal quote with its notification, which the rep can write in."""

import time
from collections.abc import Callable
from contextlib import closing, suppress
from typing import Any

import pytest

from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.api.rpc import Rpc
from tests.api.sales_quotes import GRANT, Json, charges, price_list, propose
from tests.api.slack_cards import decide
from tests.api.test_ws_atlas_mailbox_renewals import (
    A_MONTH_ON,
    CANCEL,
    WEEK,
    bought,
    moved_to,
    notices,
    renewals,
    states,
)
from tests.api.test_ws_atlas_mailboxes import (
    BOUGHT,
    DOLLAR,
    FOR_SALE,
    MAILBOXES,
    ORDERS,
    give_workspace,
    looked,
    pay,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD

PEOPLE = [
    {"name": f"Rep Number{n}", "linkedin": f"https://www.linkedin.com/in/rep-number{n}"}
    for n in range(1, 4)
]
EMAILS: Json = {"who": "The people you listed", "lines": [{"step": "work_emails", "most": 3}]}


@pytest.fixture
def app_options() -> dict[str, Any]:
    # The engine looks for its due jobs every hundredth of a second; the clock says when.
    return {"run_briefs": False, "look_every": 0.01}


@pytest.fixture(autouse=True)
def switched_on(
    monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly, fake_blitz: FakeBlitz
) -> None:
    """The server holds Esoteria's Blitz key and a price list, a work email at 20¢ and mailboxes
    at $10 a month and their domains at $15 a year, and the Profile's share of Atlas's lookups is
    3 records a month; the Profile has its Atlas-supplied workspace, where Instantly has
    pre-warmed domains for sale; Blitz knows everyone's email."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list("0.2", share=(100, 3), mailboxes=True)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(person["linkedin"], f"rep{n}@fintech{n}.com")


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline, "it never came about"
        time.sleep(0.02)


def test_deleting_a_chat_mid_work_settles_its_quote_and_its_lookups_still_count(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc, EMAILS, "Find their work emails")
    working = Hold()
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:1]}, call_id="find"))
    fake_openai.reply("Found one; now the others.", working)
    decide(rpc, card, "approve")
    working.wait_reached()

    rpc.call("session.delete", {"session_id": session_id})
    with suppress(RuntimeError):
        working.release()
    balance = rpc.call("balance.read")
    _, later = propose(fake_openai, rpc, EMAILS, "Find these three's work emails")

    # One email found at 20¢ is kept; the rest of the 60¢ set aside goes back.
    assert charges(rpc) == [200_000]
    assert (balance["held_micro_usd"], balance["available_micro_usd"]) == (0, GRANT - 200_000)
    assert "more than the 2 left of your share" in later["quote"]["held_back"]


def test_a_chat_deleted_while_its_mailbox_order_is_unknown_still_has_it_found_and_settled(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")

    rpc.call("session.delete", {"session_id": session_id})
    held = rpc.call("balance.read")["held_micro_usd"]
    looked(fake_instantly, clock)
    until(lambda: rpc.call("balance.read")["held_micro_usd"] == 0)

    assert held == 105 * DOLLAR
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert rpc.call("balance.read")["available_micro_usd"] == GRANT - 105 * DOLLAR
    assert sorted(m["address"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]) == sorted(
        BOUGHT
    )


def test_mailboxes_bought_in_a_deleted_chat_renew_and_end_in_a_chat_atlas_starts_for_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, _ = bought(fake_openai, rpc)
    rpc.call("session.delete", {"session_id": session_id})
    notices(rpc)

    moved_to(clock, A_MONTH_ON - WEEK)
    [renewal] = renewals(rpc)
    told = notices(rpc)
    listed = rpc.call("session.list")["sessions"]
    chat = renewal["session_id"]
    rpc.call("session.resume", {"session_id": chat})
    fake_openai.reply("They're yours until November 9; renew them on the card.")
    answered = rpc.submit(chat, "When do my mailboxes end?")[-1]["payload"]["text"]
    with closing(connect()) as database:
        offered = {tool["name"] for tool in frozen_tool_catalog(database, chat)}
    moved_to(clock, A_MONTH_ON)
    said = rpc.call("session.history", {"session_id": chat})["messages"][-1]["text"]
    ended = notices(rpc)

    assert chat != session_id
    assert [(entry["id"], entry["title"]) for entry in listed] == [(chat, "Your Atlas mailboxes")]
    assert [(n["session_id"], n["kind"]) for n in told] == [(chat, "approval")]
    assert answered == "They're yours until November 9; renew them on the card."
    assert "ProposeSalesQuote" in offered
    assert said.startswith("Your 6 Atlas mailboxes ended on November 9, 2026")
    assert [n for n in ended if n["session_id"] == chat] == []
    assert states(rpc) == {"ended"}
    [cancel] = [r for r in fake_instantly.requests if r.path == CANCEL]
    assert sorted(cancel.body["accounts"]) == sorted(BOUGHT)
