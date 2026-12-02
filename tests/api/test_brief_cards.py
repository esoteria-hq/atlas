"""A brief's result card carries its Grow, Save or Answer with the reason the brief run wrote
through SetBriefCategory. Briefs carry no monetary amount even with an open deal."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest

from atlas.skills.catalog import load
from atlas.tools import registry
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_brief_run_now import meeting
from tests.api.test_ws_card_worth import ACCOUNT
from tests.api.test_ws_card_worth import connected as connected
from tests.api.test_ws_card_worth import pilot as pilot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import HANG_GUARD

WHY = "The pilot review decides whether Acme buys the full plan."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def brief_for_the_acme_review(rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock) -> Json:
    """Run it now on the pre-meeting brief for Priya's pilot review; its card once it finished."""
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


def test_only_a_brief_run_is_offered_brief_category_and_it_asks_for_both() -> None:
    assert "SetBriefCategory" not in {tool["name"] for tool in registry.definitions("proactive")}
    [offered] = [t for t in registry.definitions("brief") if t["name"] == "SetBriefCategory"]
    assert offered["parameters"]["required"] == ["category", "reason"]
    assert "rep" not in offered["description"].split()


def test_every_brief_is_told_once_to_say_what_its_card_is_worth(
    rpc: Rpc, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Preparation for the Acme pilot review.")

    brief_for_the_acme_review(rpc, fake_google, clock)

    run = fake_openai.requests[-1]
    # Said by the brief instructions every brief gets, so a personal skill can't drop it, and
    # not again by the bundled skills that follow them.
    assert prompt_sent(run).count("SetBriefCategory") == 1
    for skill in ("morning-brief", "meeting-brief", "meeting-write-up"):
        assert "SetBriefCategory" not in load(skill)["content"]
