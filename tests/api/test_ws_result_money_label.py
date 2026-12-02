"""A Result gets its Grow, Save or Answer once it shows on Home
(.scratch/home-today-output/issues/03-results-get-their-money-label.md), over /ws: an action
Atlas's card carried out with nobody deciding it is researched only once Home says it drew it
(`trail.shown`), once however often it says so; reading it (`trail.list`, `unseen_results` too)
starts nothing, and once the research finishes `trail.list` carries its `financial` view; a
Result with no card record carries none."""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.tool_runs import browse
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_financial_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
LEADS = "https://crm.test/leads/priya"
LEADS_PAGE = "[7]<input id=title />\n[21]<button />Save title"
TO_SAM: Json = {
    "to": ["sam@acme.com"],
    "subject": "Renewal",
    "body": "Hi Sam, renewing the Acme plan keeps $1,200 a year.",
    "send_now": True,
}
ASSESSMENT: Json = {
    "category": "save",
    "reason": "Renewing keeps the Acme plan's yearly fee.",
    "goal": "Renew the Acme plan",
    "success_condition": "Acme renews.",
    "evidence": [{"source": "card", "quote": "renewing the Acme plan keeps $1,200 a year"}],
    "identity": {"resource": "Acme plan", "scope": "yearly renewal"},
    "amount": {"unit_amount": "1200", "quantity": "1", "currency": "USD"},
}


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _did(rpc: Rpc, **params: Any) -> list[Json]:
    return [
        record
        for record in rpc.call("trail.list", {"kind": "did", **params})["records"]
        if record["went_without_card"]
    ]


def _researched(fake_openai: FakeOpenAI) -> int:
    return sum(map(is_financial_call, fake_openai.isolated_requests))


def test_a_result_is_researched_once_home_draws_it_and_its_read_then_returns_its_figure(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime.now(UTC)
    fake_openai.reply(
        ToolCall("SubmitFinancialFindings", ASSESSMENT), isolated=True, when=is_financial_call
    )
    fake_openai.reply(ToolCall("email_send", TO_SAM))
    fake_openai.reply("Sent.")
    rpc.submit(rpc.call("session.create")["session_id"], "Send Sam the renewal note")

    # What Atlas did lists it, and Home reads it (it reads ahead too), without drawing it: nothing
    # researches it.
    _until(lambda: _did(rpc)[0]["financial"]["status"] == "ignored")
    [unshown] = _did(rpc, unseen_results=True)
    assert unshown["financial"]["status"] == "ignored"
    assert _researched(fake_openai) == 0

    rpc.call("trail.shown", {"ids": [unshown["id"]]})
    rpc.call("trail.shown", {"ids": [unshown["id"]]})
    [shown] = _did(rpc, unseen_results=True)
    assert shown["financial"]["status"] in {"pending", "researching", "assessed"}
    _until(
        lambda: _did(rpc, unseen_results=True)[0]["financial"]["status"] == "assessed",
    )
    [result] = _did(rpc, unseen_results=True)
    assert result["financial"]["category"] == "save"
    assert result["financial"]["amount_cents"] == 120000
    assert _researched(fake_openai) == 1


def test_a_result_with_no_card_record_carries_no_figure(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Typing and clicking on a website with nobody deciding it is a Result with no card record
    # (`store.trail_reviewed`); a routine Atlas saved isn't one since 2026-11-07.
    clock.now = datetime.now(UTC)
    name_cloud_computer()
    fake_cloud_computer.page(LEADS, title="Edit Priya", snapshot=LEADS_PAGE)
    browse(
        fake_openai,
        rpc,
        "Save Priya's new title on this CRM record",
        ToolCall("OpenUrl", {"url": LEADS}),
        ToolCall("TypeIntoElement", {"ref": 7, "text": "VP Sales"}),
        ToolCall("ClickElement", {"ref": 21}),
    )

    [result] = _did(rpc, unseen_results=True)
    assert result["id"].startswith("reviewed:")
    rpc.call("trail.shown", {"ids": [result["id"]]})
    [result] = _did(rpc, unseen_results=True)
    assert result["financial"] is None
    assert _researched(fake_openai) == 0
