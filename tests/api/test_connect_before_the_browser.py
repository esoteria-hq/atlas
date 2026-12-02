"""Connections before the browser (`atlas.tools.connect_first`), over /ws: work that would hand the
user the Screen, or leave a login card, on a site of an app Atlas can connect and the user hasn't
asks for the connection instead, for any such app and in chat and in work nobody watches alike;
a site of no app, or an app already connected, keeps Take over and the login card. Live
2026-11-07 a check met GitHub's "Page not found" signed out and asked the user to Take over."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.atlas_card_results import RESULT, settled
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import checked_run
from tests.api.test_ws_hubspot_connections import MAYA, connect_hubspot
from tests.api.tool_runs import script_browser_step
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.key_file import hold_clients

HUBSPOT = "https://app.hubspot.com/contacts/4421/deals"
SALESFORCE = "https://acme.lightning.force.com/lightning/o/Opportunity/list"
NO_APP = "https://portal.acme-widgets.example/invoices"
SITES = {"hubspot": (HUBSPOT, "HubSpot"), "salesforce": (SALESFORCE, "Salesforce")}
REASON = "Sign in to the portal so Atlas can read the deals."


def _connect(app: str) -> Json:
    """A Connect fix whose need line names its app."""
    name = SITES[app][1]
    return {
        "stuck_fix": "connect",
        "connector": app,
        "stuck_reason": f"Connect {name} so Atlas can read the deals.",
    }


CONNECT_INSTEAD = "has a connection the user hasn't made"


@pytest.fixture(autouse=True)
def computer(fake_cloud_computer: FakeCloudComputer, monkeypatch: pytest.MonkeyPatch) -> None:
    hold_clients(monkeypatch, "hubspot", "salesforce")
    name_cloud_computer()
    for url in (HUBSPOT, SALESFORCE, NO_APP):
        fake_cloud_computer.page(url, title="Sign in", snapshot="[4]<button />Sign in")


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    for request in reversed(fake_openai.requests):
        for item in conversation(request):
            if item["type"] == "function_call_output" and item["call_id"] == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No output for {call_id}.")


def _refusals(fake_openai: FakeOpenAI) -> list[str]:
    """Every refusal the run read, once each, oldest first."""
    said: list[str] = []
    for request in fake_openai.requests:
        for item in conversation(request):
            if item["type"] == "function_call_output":
                output: Json = json.loads(item["output"])
                if "error" in output:
                    said.append(str(output["error"]))
    return list(dict.fromkeys(said))


def _asked_to_connect_instead(fake_openai: FakeOpenAI) -> list[str]:
    """The refusals that asked for a connection instead."""
    return [said for said in _refusals(fake_openai) if CONNECT_INSTEAD in said]


def _stuck_on(fake_openai: FakeOpenAI, page: str, *fixes: Json) -> None:
    """A check that opens `page` and then publishes its stuck card with each fix in turn."""
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": page}))
    for fix in fixes:
        fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "stuck_reason": REASON, **fix}))
    fake_openai.reply("Stopping here.")


@pytest.mark.parametrize("app", ["hubspot", "salesforce"])
def test_take_over_on_a_site_of_an_app_the_user_can_connect_is_refused_for_its_connect(
    app: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    page, name = SITES[app]
    _stuck_on(fake_openai, page, {"stuck_fix": "take_over"}, _connect(app))

    card = settled(rpc, checked_run(rpc))

    [refused] = _asked_to_connect_instead(fake_openai)
    assert f"This page is {name}'s" in refused
    assert f"stuck_fix connect and connector {app!r}" in refused
    assert (card["stuck_fix"], card["stuck_connector"]) == ("connect", app)
    # The card leads with what Atlas needs, in one sentence, which its Connect key does.
    assert card["stuck_need"] == f"Connect {name} so Atlas can read the deals."


def test_take_over_on_a_site_of_no_app_stays_the_fix(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    _stuck_on(fake_openai, NO_APP, {"stuck_fix": "take_over"})

    card = settled(rpc, checked_run(rpc))

    assert _asked_to_connect_instead(fake_openai) == []
    assert card["stuck_fix"] == "take_over"
    assert card["stuck_need"] == REASON


def test_a_story_in_stuck_reason_is_refused_for_one_sentence(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    story = (
        "The failed job's annotation and traceback are only visible to an account with access. "
        "Main moved twice since, and the red moved from one shard to another."
    )
    _stuck_on(
        fake_openai,
        NO_APP,
        {"stuck_fix": "take_over", "stuck_reason": story},
        {"stuck_fix": "take_over"},
    )

    card = settled(rpc, checked_run(rpc))

    assert any("one plain sentence" in said for said in _refusals(fake_openai))
    assert card["stuck_need"] == REASON


def test_take_over_on_an_app_already_connected_stays_the_fix(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    _stuck_on(fake_openai, HUBSPOT, {"stuck_fix": "take_over"})

    card = settled(rpc, checked_run(rpc))

    assert _asked_to_connect_instead(fake_openai) == []
    assert card["stuck_fix"] == "take_over"


@pytest.mark.parametrize("app", ["hubspot", "salesforce"])
def test_a_login_card_on_a_site_of_an_app_the_user_can_connect_is_refused(
    app: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    page, name = SITES[app]
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": page}))
    fake_openai.reply(ToolCall("LeaveLoginCard", {"address": page}, call_id="login"))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, **_connect(app)}))
    fake_openai.reply("Stopping here.")

    card = settled(rpc, checked_run(rpc))

    assert f"This page is {name}'s" in _output(fake_openai, "login")["error"]
    assert (card["stuck_fix"], card["stuck_connector"]) == ("connect", app)


def test_a_login_card_on_a_site_of_no_app_is_left(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    script_browser_step(fake_openai, ToolCall("OpenUrl", {"url": NO_APP}))
    fake_openai.reply(ToolCall("LeaveLoginCard", {"address": NO_APP}, call_id="login"))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    fake_openai.reply("Done.")

    settled(rpc, checked_run(rpc))

    assert "login_card" in _output(fake_openai, "login")
