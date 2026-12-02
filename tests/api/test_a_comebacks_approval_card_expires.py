"""A Comeback's approval card that nobody answers expires as the card of any turn Atlas started
itself does: after 30 minutes it is dismissed, saying it expired before anyone answered; a typed
turn's card waits as long as the user needs
(`test_chat_approval_cards.test_a_card_in_the_users_own_turn_waits_as_long_as_they_need`)
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from typing import Any

import pytest

from atlas import config
from tests.api.comeback_chats import at, chat_with_item, ended, is_comeback, says, wait_until
from tests.api.rpc import Rpc
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT

AMOUNT = {"record": PILOT, "changes": {"amount": "25000"}}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


@pytest.fixture(autouse=True)
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _card(rpc: Rpc, card_id: str) -> dict[str, Any]:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(c for c in cards if c["id"] == card_id)


def test_a_comebacks_unanswered_approval_card_expires_after_30_minutes(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, hubspot: str
) -> None:
    config.save_rep_timezone("UTC")
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "crm_change", "level": "needs_approval"},
    )
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(ToolCall("crm_change", AMOUNT, call_id="call-amount"), when=is_comeback)
    fake_openai.reply(says("The pilot's amount waits for your Allow."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    [card] = [
        c
        for c in rpc.call("approval.list")["cards"]
        if c["kind"] == "crm.change" and c["session_id"] == session
    ]
    assert card["status"] == "pending"

    clock.now = at(9, 36)

    wait_until(lambda: _card(rpc, card["id"])["status"] == "dismissed")
    assert "expired before anyone answered it" in (_card(rpc, card["id"])["problem"] or "")
