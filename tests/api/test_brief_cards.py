"""A brief's result card carries its Grow, Save or Answer with the reason the brief run wrote
through SetBriefCategory."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest

from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_brief_run_now import meeting
from tests.api.test_ws_card_worth import ACCOUNT
from tests.api.test_ws_card_worth import connected as connected
from tests.api.test_ws_card_worth import pilot as pilot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

WHY = "The pilot review decides whether Acme buys the full plan."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def brief_for_the_acme_review(rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock) -> Json:
    rpc.call("brief.configure", {"morning": False})
    fake_google.calendar(ACCOUNT).add(
        meeting("Acme pilot review", clock.now + timedelta(days=2), "priya@acme.com")
    )
    task_id = rpc.call("routine.run", {"routine_id": "brief:pre"})["task_id"]
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card: Json = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] not in {"ready", "running"}:
            return card
        assert time.monotonic() < deadline, json.dumps(card["task"])
        time.sleep(0.02)


def test_a_meeting_brief_keeps_its_category_without_a_deal_amount(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock, pilot: str
) -> None:
    fake_openai.reply(ToolCall("SetBriefCategory", {"category": "grow", "reason": WHY}))
    fake_openai.reply("Preparation for the Acme pilot review.")

    card = brief_for_the_acme_review(rpc, fake_google, clock)

    assert refusals(fake_openai) == []
    assert (card["category"], card["category_reason"]) == ("grow", WHY)
    assert card["worth"] is None
    assert card["estimate"] is None


def test_a_category_out_of_shape_or_with_no_reason_is_refused(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply(ToolCall("SetBriefCategory", {"category": "maybe", "reason": WHY}))
    fake_openai.reply(ToolCall("SetBriefCategory", {"category": "save", "reason": " "}))
    fake_openai.reply("Preparation for the Acme pilot review.")

    card = brief_for_the_acme_review(rpc, fake_google, clock)

    assert len(refusals(fake_openai)) == 2
    assert (card["category"], card["category_reason"]) == ("answer", "")
