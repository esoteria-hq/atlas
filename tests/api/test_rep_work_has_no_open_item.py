"""Cards that stay tied to their meeting or the rep's request belong to no Open item, even with
the rep's items open: a brief's card, and the review card of something the rep asked for in chat
(`test_cards_belong_to_open_items.py` has the cards of Atlas's own work)."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store import execution_cards
from atlas.store.db import connect
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_brief_cards import WHY, brief_for_the_acme_review
from tests.api.test_ws_card_worth import connected as connected
from tests.api.test_ws_card_worth import proposed
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def test_a_brief_card_belongs_to_no_open_item(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock, connected: str
) -> None:
    item = an_open_item("acme-pilot-review", "Prepare the Acme pilot review.")
    fake_openai.reply(ToolCall("SetBriefCategory", {"category": "grow", "reason": WHY}))
    fake_openai.reply("Preparation for the Acme pilot review.")

    card = brief_for_the_acme_review(rpc, fake_google, clock)

    with closing(connect()) as database:
        brief = execution_cards.find(database, card["task"]["id"])
        assert brief is not None and brief.open_item_id is None
        assert execution_cards.shown_cards(database, item) == []


def test_a_chat_request_review_card_belongs_to_no_open_item(
    rpc: Rpc, fake_openai: FakeOpenAI, connected: str
) -> None:
    item = an_open_item()

    card = proposed(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["sam@globex.com"], "subject": "Pilot handoff", "body": "Friday works."},
    )

    assert [listed["id"] for listed in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert rpc.call("execution.list")["cards"] == []
    with closing(connect()) as database:
        assert execution_cards.shown_cards(database, item) == []
