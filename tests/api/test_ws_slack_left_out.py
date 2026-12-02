"""Someone Left out on their Rolodex page gets no Slack DM from Atlas: a DM or group DM to them is
refused before any card, found by the address Slack gives them or by their Slack handle; a post in
a channel they are in is no message to them."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, connect_esoteria, propose, tool_output
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackChannel
from tests.left_out_pages import left_out, person

type Json = dict[str, Any]

REFUSED = (
    "Atlas leaves Priya Rao ({}) out of every draft: the user asked it to (She moved to a"
    " competitor). The user can lift it by telling Atlas to write to them again."
)


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


@pytest.mark.parametrize(
    "people", [["Priya Rao"], ["priya@acme.com", "Sam Lee"]], ids=["dm", "group-dm"]
)
def test_a_new_dm_to_someone_left_out_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, people: list[str]
) -> None:
    left_out("priya@acme.com", by="user", why="She moved to a competitor", name="Priya Rao")

    _, events = propose(fake_openai, rpc, {"people": people, "text": "Thursday works."})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {"error": REFUSED.format("priya@acme.com")}
    assert fake_slack.calls("chat.postMessage") == []


def test_a_dm_the_user_has_with_someone_left_out_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.content(ESOTERIA).add(
        SlackChannel("D0PRIYA", kind="im", members=("U0VIVEK", "U0PRIYA"))
    )
    left_out("priya@acme.com", by="user", why="She moved to a competitor", name="Priya Rao")

    _, events = propose(fake_openai, rpc, {"channel": "D0PRIYA", "text": "Thursday works."})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {"error": REFUSED.format("priya@acme.com")}


def test_someone_left_out_by_their_slack_handle_gets_no_dm(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    person("Priya Rao", "slack:T0ESO/U0PRIYA")
    left_out("slack:T0ESO/U0PRIYA", by="user", why="She moved to a competitor")

    _, events = propose(fake_openai, rpc, {"people": ["U0PRIYA"], "text": "Thursday works."})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {"error": REFUSED.format("slack:T0ESO/U0PRIYA")}


def test_a_post_in_a_channel_someone_left_out_is_in_still_goes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    left_out("priya@acme.com", by="user", why="She moved to a competitor", name="Priya Rao")

    _, events = propose(fake_openai, rpc, {"channel": "#acme-deal", "text": "Thursday works."})

    assert "approval.request" in [e["type"] for e in events]
