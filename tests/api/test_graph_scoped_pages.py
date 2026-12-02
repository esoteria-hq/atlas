"""A Teams conversation's pages are read newest first, only down to what Atlas already saw."""

import json
import time
from typing import Any

from atlas.integrations.graph_event_bindings import Binding, GraphProduct, save
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_graph_basic_notifications import result
from tests.api.test_graph_events import ROUTE, SECRET, graph_tells_atlas
from tests.api.test_graph_mail_catchup import application
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def health(rpc: Rpc, product: str):
    return next(
        entry
        for entry in rpc.call("source.list")["connections"]
        if entry["provider"] == "microsoft" and entry["product"] == product
    )


def wait_health(rpc: Rpc, product: str, state: str) -> None:
    until = time.monotonic() + HANG_GUARD
    while (now := health(rpc, product))["state"] != state:
        assert time.monotonic() < until, json.dumps(now)
        time.sleep(0.05)


def selected_binding(account: str, product: GraphProduct, resource: str) -> None:
    """The one binding the engine reads, saved whole as the engine saves one: no binding of
    another product is ever there for a pass in flight to find changed under it."""
    save(
        ROUTE,
        Binding(
            connection_id=account,
            resource=resource,
            product=product,
            client_state=SECRET,
            subscription_id="",
            revision=1,
            notification_url="https://atlas.test/events/graph/" + ROUTE,
            expires_at=1999999999,
            tenant_id="tenant-one",
        ),
    )


def current_content(
    microsoft: FakeMicrosoft, product: str, resource: str, identifier: str, text: str
) -> None:
    microsoft.answer(
        "GET",
        "/" + resource + "/" + identifier,
        {"id": identifier, "body": {"content": text}}
        if product == "teams"
        else {"id": identifier, "meetingId": "customer-meeting"},
    )
    if product == "transcripts":
        microsoft.answer_text(
            "/" + resource + "/" + identifier + "/content",
            "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nBuyer: " + text,
        )


def test_teams_messages_are_read_newest_first_only_down_to_the_first_page_already_seen(
    fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    resource = "chats/customer-chat/messages"
    fake_openai.reply("Connection assessed quietly.")
    first_page: dict[str, Any] = {
        "value": [{"id": f"old-{number}"} for number in range(3)],
        "@odata.nextLink": "https://graph.microsoft.com/v1.0/" + resource + "?$skiptoken=second",
    }
    fake_microsoft.answer("GET", "/" + resource, first_page)
    fake_microsoft.answer_page("/" + resource, "second", {"value": [{"id": "older"}]})
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        selected_binding(account, "teams", resource)
        wait_health(rpc, "Teams", "monitoring")
        first_page["value"].insert(0, {"id": "new-first"})
        current_content(fake_microsoft, "teams", resource, "new-first", "New customer commitment.")
        result(fake_openai, "New Teams message")
        graph_tells_atlas(account, clock)
        wait_calls(rpc, fake_openai, 2)
        assert "New customer commitment" in str(fake_openai.requests[-1]["input"])
        graph_tells_atlas(account, clock)
        time.sleep(0.8)
        assert len(fake_openai.requests) == 2
        assert not any(
            call.url.params.get("$skiptoken") for call in fake_microsoft.calls("/" + resource)
        )
