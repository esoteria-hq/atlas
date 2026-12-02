"""Documented basic Graph identities and later edits reach fresh current context and cards."""

import json

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_graph_events import (
    ROUTE,
    SECRET,
    configured,
    notification,
)
from tests.api.test_graph_events import (
    app_options as app_options,
)
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def result(model: FakeOpenAI, title: str) -> None:
    model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": title,
                "text": title,
                "category": "grow",
                "reason": "Current customer evidence supports this opportunity.",
                "open_item": an_open_item("item: " + title, title),
            },
        )
    )


@pytest.mark.parametrize(
    "resource,odata",
    [
        (
            "teams/team-one/channels/channel-one/messages",
            "teams('team-one')/channels('channel-one')/messages('message-one')",
        ),
        ("chats/customer-chat/messages", "chats('customer-chat')/messages('message-one')"),
    ],
)
def test_documented_basic_teams_odata_identity_reads_its_owned_current_message(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    resource: str,
    odata: str,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(path.read_text())
    binding.update(product="teams", resource=resource, subscription_id="sub-teams")
    path.write_text(json.dumps(binding))
    fake_microsoft.answer("GET", "/" + resource, {"value": []})
    fake_microsoft.answer(
        "GET",
        "/" + resource + "/message-one",
        {"id": "message-one", "body": {"content": "Current customer PO is approved."}},
    )
    result(fake_openai, "Current PO ready")
    raw = {
        "value": [
            {
                "subscriptionId": "sub-teams",
                "clientState": SECRET,
                "tenantId": "tenant-one",
                "changeType": "created",
                "resource": odata,
                "resourceData": {
                    "id": "message-one",
                    "@odata.type": "#Microsoft.Graph.chatMessage",
                    "@odata.id": odata,
                },
            }
        ]
    }
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    card = rpc.call("execution.list")["cards"][0]
    assert finished(rpc, card["id"])["title"] == "Current PO ready"
    assert "Current customer PO is approved" in str(fake_openai.requests[-1]["input"])
    raw["value"][0]["resource"] = (
        "teams('other-team')/channels('channel-one')/messages('message-one')"
    )
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 403


def test_a_later_identity_only_update_wakes_atlas_again_for_a_changed_actual_event(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    raw = notification(resourceData={"id": "event-one", "@odata.type": "#Microsoft.Graph.Event"})
    result(fake_openai, "First meeting update")
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    finished(rpc, rpc.call("execution.list")["cards"][0]["id"])
    fake_microsoft.answer(
        "GET",
        "/me/events/event-one",
        {
            "id": "event-one",
            "subject": "Customer meeting moved again to Friday",
            "start": {"dateTime": "2026-10-17T13:00:00", "timeZone": "UTC"},
        },
    )
    result(fake_openai, "Second meeting update")
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 202
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert {finished(rpc, card["id"])["title"] for card in cards} == {
        "First meeting update",
        "Second meeting update",
    }
    assert "moved again to Friday" in str(fake_openai.requests[-1]["input"])
