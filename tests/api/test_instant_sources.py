"""The apps that tell Atlas of a change are set up the moment the user connects them, through the
server's route broker, and taken down when they disconnect: nobody sets anything up by hand."""

import time
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import google, google_event_bindings, graph_event_bindings, slack_events
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, ROWAN
from tests.api.slack_chat import connect_slack
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import GMAIL_DOOR, SLACK_DOOR, FakeRouteBroker
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


@pytest.fixture
def route_broker() -> FakeRouteBroker:
    return FakeRouteBroker()


@pytest.fixture
def app_options(route_broker: FakeRouteBroker) -> dict[str, Any]:
    return {"observe_sources": True, "route_broker": route_broker}


def eventually[T](read: Callable[[], T], done: Callable[[T], bool]) -> T:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        value = read()
        if done(value):
            return value
        assert time.monotonic() < deadline, f"never happened: {value!r}"
        time.sleep(0.02)


def google_products(account: str) -> dict[str, google_event_bindings.Binding]:
    return {bound.product: bound for _route, bound in google_event_bindings.for_connection(account)}


def calendars(google: FakeGoogle) -> None:
    google.answer(
        "GET",
        "www.googleapis.com",
        "/calendar/v3/users/me/calendarList",
        {
            "items": [
                {"id": "team@group.calendar.google.com"},
                {"id": "rep@acme.com", "primary": True},
            ]
        },
    )


def test_connecting_google_sets_up_gmail_its_calendars_and_drive_to_tell_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    calendars(fake_google)
    fake_openai.reply("Connected source assessed privately.")

    account = connect_google(rpc, browser, fake_google, "rep@acme.com")

    products = eventually(lambda: google_products(account), lambda found: len(found) == 3)
    gmail, calendar, drive = products["gmail"], products["calendar"], products["drive"]
    assert gmail.resources == ("rep@acme.com",)
    assert gmail.callback_url == f"https://atlas.example.com/events/google/{GMAIL_DOOR}"
    assert gmail.topic == "projects/acme/topics/gmail"
    assert calendar.resources == ("rep@acme.com", "team@group.calendar.google.com")
    assert drive.resources == (google_event_bindings.WHOLE_DRIVE,)
    assert [request["provider"] for request in route_broker.ops("route")] == ["google", "google"]
    assert [request["connection_id"] for request in route_broker.ops("gmail")] == [account]
    watch = eventually(
        lambda: [
            c for c in fake_google.calls("gmail.googleapis.com") if c.url.path.endswith("/watch")
        ],
        bool,
    )[0]
    assert watch.body == {
        "topicName": "projects/acme/topics/gmail",
        "labelIds": ["SPAM", "TRASH"],
        "labelFilterBehavior": "exclude",
    }


def test_a_calendar_the_rep_gains_later_tells_atlas_once_google_is_set_up_again(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    calendars(fake_google)
    fake_openai.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    first = eventually(lambda: google_products(account), lambda found: len(found) == 3)
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        "/calendar/v3/users/me/calendarList",
        {
            "items": [
                {"id": "rep@acme.com", "primary": True},
                {"id": "team@group.calendar.google.com"},
                {"id": "launch@group.calendar.google.com"},
            ]
        },
    )

    connect_google(rpc, browser, fake_google, "rep@acme.com")

    calendar = eventually(
        lambda: google_products(account)["calendar"],
        lambda bound: "launch@group.calendar.google.com" in bound.resources,
    )
    assert calendar.revision == first["calendar"].revision + 1
    assert google_products(account)["gmail"] == first["gmail"]


def test_disconnecting_google_stops_its_notices_and_forgets_its_routes(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    calendars(fake_google)
    fake_openai.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    eventually(lambda: google_products(account), lambda found: len(found) == 3)

    rpc.call("connection.remove", {"connection_id": account})

    assert any(
        c.url.path.endswith("/users/me/stop") for c in fake_google.calls("gmail.googleapis.com")
    )
    assert route_broker.ops("forget") == [{"op": "forget", "connection_id": account}]
    assert google_event_bindings.for_connection(account) == []


def test_one_notice_that_wont_stop_leaves_the_others_stopped_on_disconnect(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    from atlas.integrations import google_channel_bindings as channels

    calendars(fake_google)
    expires = str(int((time.time() + 86400) * 1000))
    calendar_ids = {route_broker.mailbox, "team@group.calendar.google.com"}
    for calendar in calendar_ids:
        fake_google.answer(
            "POST",
            "www.googleapis.com",
            f"/calendar/v3/calendars/{calendar}/events/watch",
            {"resourceId": "calendar-" + calendar, "expiration": expires},
        )
    fake_google.answer("POST", "www.googleapis.com", "/calendar/v3/channels/stop", {})
    fake_google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/stop",
        {"error": {"code": 500, "message": "Backend Error"}},
        status=500,
    )
    fake_openai.reply("Connected source assessed privately.")
    scopes = [scope for product, scope in google.PRODUCTS if product in {"Gmail", "Calendar"}]
    account = connect_google(rpc, browser, fake_google, route_broker.mailbox, scopes=scopes)
    calendar_route = eventually(
        lambda: [
            r for r, b in google_event_bindings.for_connection(account) if b.product == "calendar"
        ],
        bool,
    )[0]
    watched = eventually(
        lambda: channels.for_route(calendar_route),
        lambda found: {channel.resource for channel in found} == calendar_ids,
    )

    rpc.call("connection.remove", {"connection_id": account})

    stopped = [
        call.body
        for call in fake_google.calls("www.googleapis.com")
        if call.url.path == "/calendar/v3/channels/stop"
    ]
    assert len(stopped) == len(watched)
    for channel in watched:
        assert {"id": channel.id, "resourceId": channel.resource_id} in stopped
    assert any(
        call.url.path == "/gmail/v1/users/me/stop"
        for call in fake_google.calls("gmail.googleapis.com")
    )
    assert route_broker.ops("forget") == [{"op": "forget", "connection_id": account}]


def test_an_app_the_broker_cant_route_says_so_on_its_source_health(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    route_broker.refuse = "Instant Gmail isn't set up on this server yet."
    calendars(fake_google)
    fake_openai.reply("Connected source assessed privately.")

    account = connect_google(rpc, browser, fake_google, "rep@acme.com")

    problems = eventually(
        lambda: [
            source["reason"]
            for source in rpc.call("source.list")["connections"]
            if source["connection_id"] == account and source["state"] == "needs_setup"
        ],
        bool,
    )
    assert "Instant Gmail isn't set up on this server yet." in problems


def graph_answers(microsoft: FakeMicrosoft) -> None:
    microsoft.answer("GET", "/me/events", {"value": []})
    microsoft.answer("GET", "/me/drive", {"id": "drive-1"})
    microsoft.answer("GET", "/drives/drive-1/root", {"id": "root"})
    microsoft.answer("GET", "/me/chats", {"value": [{"id": "19:deal-chat"}]})
    microsoft.answer("GET", "/chats/19:deal-chat/messages", {"value": []})
    microsoft.answer("GET", "/me/joinedTeams", {"value": [{"id": "team-1"}]})
    microsoft.answer("GET", "/teams/team-1/channels", {"value": [{"id": "19:general"}]})
    microsoft.answer("GET", "/teams/team-1/channels/19:general/messages", {"value": []})
    microsoft.answer(
        "POST", "/subscriptions", {"id": "sub-1", "expirationDateTime": "2100-01-01T00:00:00Z"}
    )


def graph_resources(account: str) -> set[str]:
    return {bound.resource for _route, bound in graph_event_bindings.for_connection(account)}


def test_connecting_microsoft_subscribes_outlook_onedrive_and_teams_to_tell_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    graph_answers(fake_microsoft)
    fake_openai.reply("Connected source assessed privately.")

    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")

    resources = eventually(lambda: graph_resources(account), lambda found: len(found) == 6)
    assert resources == {
        "me/messages",
        "me/events",
        "users/user-rep@contoso.com/onlineMeetings/getAllTranscripts",
        "drives/drive-1/root",
        "chats/19:deal-chat/messages",
        "teams/team-1/channels/19:general/messages",
    }
    assert {request["provider"] for request in route_broker.ops("route")} == {"graph"}
    subscribed = fake_microsoft.calls("/subscriptions")
    assert len(subscribed) == 6
    # The OneDrive form Graph takes for personal and work accounts alike.
    asked = {call.body["resource"] for call in subscribed if call.body}
    assert "me/drive/root" in asked
    assert not any(resource.startswith("drives/") for resource in asked)

    rpc.call("connection.remove", {"connection_id": account})

    assert fake_microsoft.calls("/subscriptions/sub-1")
    assert route_broker.ops("forget") == [{"op": "forget", "connection_id": account}]


@pytest.mark.parametrize("broken", ["/me/drive", "/me/chats", "/me/joinedTeams"])
def test_a_failed_microsoft_product_does_not_block_other_subscriptions(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    broken: str,
) -> None:
    graph_answers(fake_microsoft)
    fake_microsoft.answer(
        "GET", broken, {"error": {"code": "accessDenied", "message": "Unavailable product"}}, 403
    )
    fake_openai.reply("Connected source assessed privately.")

    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")

    expected = {
        "me/messages",
        "me/events",
        "users/user-rep@contoso.com/onlineMeetings/getAllTranscripts",
    }
    if broken != "/me/drive":
        expected.add("drives/drive-1/root")
    if broken != "/me/chats":
        expected.add("chats/19:deal-chat/messages")
    if broken != "/me/joinedTeams":
        expected.add("teams/team-1/channels/19:general/messages")
    assert eventually(lambda: graph_resources(account), lambda found: expected <= found) == expected
    assert any(
        source["state"] == "needs_setup" and "Microsoft" in (source["reason"] or "")
        for source in rpc.call("source.list")["connections"]
        if source["connection_id"] == account
    )


def test_microsoft_subscribes_every_page_of_the_users_chats_teams_and_channels(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    graph_answers(fake_microsoft)
    for path, first, last in (
        ("/me/chats", "19:deal-chat", "19:later-chat"),
        ("/me/joinedTeams", "team-1", "team-2"),
        ("/teams/team-1/channels", "19:general", "19:later-channel"),
    ):
        fake_microsoft.answer(
            "GET",
            path,
            {
                "value": [{"id": first}],
                "@odata.nextLink": "https://graph.microsoft.com/v1.0" + path + "?$skiptoken=next",
            },
        )
        fake_microsoft.answer_page(path, "next", {"value": [{"id": last}]})
    fake_microsoft.answer("GET", "/teams/team-2/channels", {"value": [{"id": "19:other"}]})
    for resource in (
        "/chats/19:later-chat/messages",
        "/teams/team-1/channels/19:later-channel/messages",
        "/teams/team-2/channels/19:other/messages",
    ):
        fake_microsoft.answer("GET", resource, {"value": []})
    fake_openai.reply("Connected source assessed privately.")

    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")

    resources = eventually(lambda: graph_resources(account), lambda found: len(found) == 9)
    assert "chats/19:later-chat/messages" in resources
    assert "teams/team-1/channels/19:later-channel/messages" in resources
    assert "teams/team-2/channels/19:other/messages" in resources


def test_teams_channels_tell_atlas_only_where_the_company_admin_consented(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    graph_answers(fake_microsoft)
    fake_openai.reply("Connected source assessed privately.")
    scopes = [scope for scope in MICROSOFT_SCOPES if scope != "ChannelMessage.Read.All"]
    fake_microsoft.accept_code("ms-code", "rep@contoso.com", scopes=scopes)
    started: str = rpc.call("connection.start", {"provider": "microsoft"})["url"]
    state = dict(parse_qsl(urlsplit(started).query))["state"]
    browser.get("/oauth/callback", params={"code": "ms-code", "state": state})
    account = rpc.call("connection.list")["connections"][0]["id"]

    resources = eventually(lambda: graph_resources(account), lambda found: len(found) == 5)
    assert "teams/team-1/channels/19:general/messages" not in resources
    assert not fake_microsoft.calls("/me/joinedTeams")


def test_connecting_slack_routes_the_reps_dms_and_channels_and_follows_their_joins(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
    monkeypatch: pytest.MonkeyPatch,
    clock: MovableClock,
) -> None:
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "slack-signing-secret-0123456789")
    fake_openai.reply("Connected source assessed privately.")

    connect_slack(rpc, browser, fake_slack, ESOTERIA, ROWAN)
    account = rpc.call("connection.list")["connections"][0]["id"]

    [(key, bound)] = eventually(lambda: slack_events.for_connection(account), bool)
    assert key.startswith(SLACK_DOOR)
    assert (bound.workspace_id, bound.channel_ids, bound.revision) == ("T1", ("C0DEAL", "D0REP"), 1)
    assert route_broker.ops("slack") == [
        {"op": "slack", "connection_id": account, "token": route_broker.ops("slack")[0]["token"]}
    ]

    signed_slack_membership(browser, account, key, int(clock().timestamp()))

    eventually(lambda: route_broker.ops("slack"), lambda found: len(found) == 2)
    [(_key, again)] = slack_events.for_connection(account)
    assert again.revision == bound.revision
    assert again.channel_ids == ("C0DEAL", "D0REP")


def signed_slack_membership(browser: TestClient, account: str, key: str, now: int) -> None:
    import hashlib
    import hmac
    import json

    body = json.dumps(
        {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": "Ev-join",
            "event": {"type": "member_joined_channel", "channel": "C0NEW", "user": "U1"},
        }
    ).encode()
    stamp = str(now)
    signed = hmac.new(
        b"slack-signing-secret-0123456789", b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
    )
    answer = browser.post(
        "/events/slack/" + key[:32],
        content=body,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": "v0=" + signed.hexdigest(),
            "x-atlas-slack-connection": account,
        },
    )
    assert answer.status_code == 202


def test_starting_again_upgrades_a_manually_narrowed_drive_binding(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    from dataclasses import replace

    calendars(fake_google)
    fake_openai.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    eventually(lambda: google_products(account), lambda found: len(found) == 3)
    route, bound = next(
        (route, bound)
        for route, bound in google_event_bindings.for_connection(account)
        if bound.product == "drive"
    )
    google_event_bindings.save(route, replace(bound, resources=("selected-folder",), revision=2))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    upgraded = eventually(
        lambda: google_products(account)["drive"],
        lambda current: current.resources == (google_event_bindings.WHOLE_DRIVE,),
    )
    assert upgraded.revision == 3
