"""Admin-consented transcript subscriptions deliver only the connected user's meeting evidence."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import graph_event_bindings
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually, graph_answers
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import FakeRouteBroker


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "route_broker": FakeRouteBroker()}


def test_admin_consented_transcripts_push_current_content_and_refuse_another_user(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI
) -> None:
    graph_answers(fake_microsoft)
    fake_microsoft.answer(
        "GET",
        "/me",
        {
            "id": "user-one",
            "mail": "rep@contoso.com",
            "displayName": "Rep",
            "userPrincipalName": "rep@contoso.com",
        },
    )
    fake_openai.reply("Connection assessed quietly.")
    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    route, bound = eventually(
        lambda: [
            (route, bound)
            for route, bound in graph_event_bindings.for_connection(account)
            if bound.product == "transcripts"
        ],
        bool,
    )[0]
    assert bound.resource == "users/user-one/onlineMeetings/getAllTranscripts"
    assert bound.subscription_id
    resource = "me/onlineMeetings/customer-meeting/transcripts/transcript-one"
    fake_microsoft.answer("GET", "/" + resource, {"id": "transcript-one"})
    fake_microsoft.answer_text(
        "/" + resource + "/content",
        "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nBuyer: The pilot is approved.",
    )
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("The transcript has been investigated quietly.")
    payload = {
        "value": [
            {
                "subscriptionId": bound.subscription_id,
                "clientState": bound.client_state,
                "changeType": "created",
                "resource": resource.replace("me/", "users/user-one/", 1),
            }
        ]
    }
    assert browser.post("/events/graph/" + route, json=payload).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    assert "The pilot is approved" in str(fake_openai.requests[-1]["input"])
    payload["value"][0]["resource"] = resource.replace("me/", "users/another-user/", 1)
    assert browser.post("/events/graph/" + route, json=payload).status_code == 403
