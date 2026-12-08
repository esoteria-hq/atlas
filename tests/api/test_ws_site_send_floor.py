"""The floor holds for website sends too, over /ws with a scripted reviewer."""

import json
from typing import Any

import pytest

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import browse
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import proposed, reviewed

type Json = dict[str, Any]

PAGE = "https://shop.example.com/checkout"


def _press(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, button: str
) -> str:
    name_cloud_computer()
    fake_cloud_computer.page(PAGE, title="Checkout", snapshot=f"[21]<button />{button}")
    fake_cloud_computer.parks(
        21,
        Parked(
            parked_id="parked-1",
            url=PAGE,
            title="Checkout",
            button=button,
            fields=[ParkedField("Note", "Thanks")],
            picture="",
        ),
    )
    return browse(
        fake_openai,
        rpc,
        f"Press {button} on the shop's checkout page.",
        ToolCall("OpenUrl", {"url": PAGE}),
        ToolCall("ProposeElementClick", {"ref": 21, "summary": f"{button} on the shop"}),
    )


def _site_reviews(fake_openai: FakeOpenAI) -> list[Json]:
    return [
        body for body in reviewed(fake_openai) if proposed(body)["tool"] not in {"Task", "OpenUrl"}
    ]


def _pressed(fake_cloud_computer: FakeCloudComputer) -> bool:
    return any(r.path == "/parked/send" for r in fake_cloud_computer.requests)


def test_a_website_send_the_user_asked_for_goes_once_auto_review_lets_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _press(fake_openai, rpc, fake_cloud_computer, "Send")

    [checked] = _site_reviews(fake_openai)
    assert "Press Send on the shop's checkout page." in json.dumps(checked)
    assert _pressed(fake_cloud_computer)


def test_a_website_send_that_goes_at_once_goes_in_the_turn_its_run_holds(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _press(fake_openai, rpc, fake_cloud_computer, "Send")

    (parked,) = [r for r in fake_cloud_computer.requests if r.path == "/browser/park"]
    (sent,) = [r for r in fake_cloud_computer.requests if r.path == "/parked/send"]
    assert sent.body["run"] == parked.body["session_id"]


@pytest.mark.parametrize("button", ["Pay now", "Place order", "Delete account", "Grant access"])
def test_a_website_button_that_pays_deletes_or_grants_access_keeps_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer, button: str
) -> None:
    session = _press(fake_openai, rpc, fake_cloud_computer, button)

    cards = rpc.call("approval.list")["cards"]
    assert [(c["kind"], c["status"], c["session_id"]) for c in cards] == [
        ("browser.send", "pending", session)
    ]
    assert _site_reviews(fake_openai) == []
    assert not _pressed(fake_cloud_computer)
