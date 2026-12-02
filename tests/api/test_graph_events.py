"""Protected Graph receipts reach the normal engine with actual current source context."""

import json
import time
from datetime import UTC, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

ROUTE = "d" * 32
SECRET = "graph-client-state-test-only-0123456789"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def configured(rpc: Rpc, browser: TestClient, microsoft: FakeMicrosoft, model: FakeOpenAI) -> str:
    model.reply("Connection assessed quietly.")
    account = connect_microsoft(rpc, browser, microsoft, "rep@contoso.com")
    wait_calls(rpc, model, 1)
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")).write_text(
        json.dumps(
            {
                "connection_id": account,
                "resource": "me/events",
                "product": "calendar",
                "client_state": SECRET,
                "subscription_id": "sub-calendar",
                "revision": 1,
                "notification_url": "https://atlas.test/events/graph/" + ROUTE,
                "expires_at": 1999999999,
                "tenant_id": "tenant-one",
            }
        )
    )
    microsoft.answer(
        "GET",
        "/me/events/event-one",
        {
            "id": "event-one",
            "subject": "Current customer review moved",
            "start": {"dateTime": "2026-10-16T13:00:00", "timeZone": "UTC"},
            "end": {"dateTime": "2026-10-16T14:00:00", "timeZone": "UTC"},
            "iCalUId": "customer-review-occurrence",
            "isCancelled": False,
            "type": "occurrence",
            "originalStart": "2026-10-15T13:00:00Z",
            "attendees": [],
        },
    )
    return account


def graph_tells_atlas(account: str, clock: MovableClock) -> None:
    """The subscription's notice as its route hands it on: the resource is read now."""
    from contextlib import closing

    from atlas.store import db, source_wakes

    with closing(db.connect()) as database:
        source_wakes.wake(database, account, "graph:" + ROUTE + ":1", clock().timestamp())


def notification(**overrides: object) -> dict[str, object]:
    return {
        "value": [
            {
                "subscriptionId": "sub-calendar",
                "clientState": SECRET,
                "tenantId": "tenant-one",
                "changeType": "updated",
                "resource": "me/events/event-one",
                "resourceData": {"id": "event-one", "@odata.etag": "version-two"},
                **overrides,
            }
        ]
    }


def test_graph_callback_reads_current_occurrence_and_delivers_one_card(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    validation = browser.post("/events/graph/" + ROUTE, params={"validationToken": "opaque+token"})
    assert validation.status_code == 200 and validation.text == "opaque+token"
    assert validation.headers["content-type"].startswith("text/plain")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Customer review moved",
                "text": "The current occurrence is on October 16.",
                "category": "grow",
                "reason": "Prepare for the existing customer opportunity.",
                "open_item": an_open_item(),
            },
        )
    )
    receipt = browser.post("/events/graph/" + ROUTE, json=notification())
    assert receipt.status_code == 202
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    assert finished(rpc, cards[0]["id"])["category"] == "grow"
    assert "Current customer review moved" in str(fake_openai.requests[-1]["input"])
    assert SECRET not in str(fake_openai.requests)
    assert browser.post("/events/graph/" + ROUTE, json=notification()).json()["duplicates"] == 1


@pytest.mark.parametrize("bad", ["clientState", "subscriptionId", "tenantId", "resource"])
def test_graph_callback_cannot_choose_another_subscription_or_resource(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    bad: str,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    assert (
        browser.post("/events/graph/" + ROUTE, json=notification(**{bad: "other"})).status_code
        == 403
    )
    assert len(fake_openai.requests) == 1


def test_graph_unknown_connection_after_removal_cannot_investigate(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    account = configured(rpc, browser, fake_microsoft, fake_openai)
    rpc.call("connection.remove", {"connection_id": account})
    assert browser.post("/events/graph/" + ROUTE, json=notification()).status_code == 404
    assert len(fake_openai.requests) == 1


def test_drive_delta_recovers_a_changed_file_with_actual_extracted_content(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    from tests.fakes.fake_microsoft import OneDriveFile

    account = configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(product="drive", resource="drives/drive-one/root")
    delta = "https://graph.microsoft.com/v1.0/drives/drive-one/root/delta?token=next"
    fake_microsoft.answer(
        "GET", "/drives/drive-one/root/delta", {"value": [], "@odata.deltaLink": delta}
    )
    fake_microsoft.drive("rep@contoso.com").add(
        OneDriveFile(
            "pilot-doc",
            "Pilot terms.txt",
            b"The approved pilot term is three years.",
            drive_id="drive-one",
        )
    )
    fake_microsoft.answer(
        "GET",
        "/drives/drive-one/items/pilot-doc",
        {
            "id": "pilot-doc",
            "name": "Pilot terms.txt",
            "parentReference": {"driveId": "drive-one"},
            "file": {"mimeType": "text/plain"},
            "size": 46,
        },
    )
    binding_path.write_text(json.dumps(binding))
    time.sleep(0.7)
    fake_microsoft.answer(
        "GET",
        "/drives/drive-one/root/delta",
        {
            "value": [{"id": "pilot-doc", "lastModifiedDateTime": "2026-10-14T11:00:00Z"}],
            "@odata.deltaLink": delta,
        },
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot terms ready",
                "text": "The current pilot term is three years.",
                "category": "grow",
                "reason": "The current proposal supports the customer opportunity.",
                "open_item": an_open_item(),
            },
        )
    )
    graph_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert "approved pilot term is three years" in str(fake_openai.requests[-1]["input"])
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_onedrive_notices_in_the_forms_graph_sends_are_accepted(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    # A personal account: no company tenant.
    binding.update(
        product="drive",
        resource="drives/drive-one/root",
        user_id="user-one",
        tenant_id="",
        own_drive=True,
    )
    binding_path.write_text(json.dumps(binding))
    fake_microsoft.answer("GET", "/drives/drive-one/root/delta", {"value": []})
    # OneDrive's own example names no change type; Graph may also name the user or the drive.
    for resource in ["/me/drive/root", "Users/user-one/drive/root", "drives/drive-one/root"]:
        sent = {"subscriptionId": "sub-calendar", "clientState": SECRET, "resource": resource}
        response = browser.post("/events/graph/" + ROUTE, json={"value": [sent]})
        assert response.status_code == 202, resource
    another = {"subscriptionId": "sub-calendar", "clientState": SECRET, "resource": "drives/x/root"}
    assert browser.post("/events/graph/" + ROUTE, json={"value": [another]}).status_code == 403


def test_a_large_batch_of_graph_notices_is_accepted_whole(
    rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI
) -> None:
    # Graph batches changes with no documented limit; a refused batch is retried whole, then lost.
    configured(rpc, browser, fake_microsoft, fake_openai)
    batch = [
        {
            "subscriptionId": "sub-calendar",
            "clientState": SECRET,
            "tenantId": "tenant-one",
            "changeType": "updated",
            "resource": "me/events/event-one",
            "resourceData": {"id": "event-one", "@odata.etag": f"v{n}"},
        }
        for n in range(150)
    ]
    response = browser.post("/events/graph/" + ROUTE, json={"value": batch})
    assert response.status_code == 202
    assert response.json()["accepted"] is True


def test_graph_mail_reads_current_rep_sent_message_without_inventing_a_reply_wait(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.fakes.fake_microsoft import OutlookMail

    configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(product="mail", resource="me/messages", user_id="rep-guid", tenant_id="")
    binding_path.write_text(json.dumps(binding))
    fake_microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            "immutable-sent-one",
            "handoff-conversation",
            "rep@contoso.com",
            "Final paid receipt",
            text="This is your paid receipt; no response is needed.",
            folder="sentitems",
        )
    )
    fake_openai.reply(
        "The rep's independent receipt is complete; no reply is expected, no pending work."
    )
    raw = notification(
        resource="Users/rep-guid@tenant-one/Messages/immutable-sent-one",
        changeType="created",
        resourceData={"id": "immutable-sent-one", "@odata.etag": "v1"},
    )
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    assert "no response is needed" in str(fake_openai.requests[-1]["input"])
    assert "immutable-sent-one" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


def atlas_sent(account: str, message_id: str) -> None:
    """A successful email.send receipt for `message_id`: the mail is Atlas's own send."""
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s-echo', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, summary, status, result_id, created_at) VALUES ('echo', 's-echo',"
            " 'call-echo', ?, 'rep@contoso.com', 'email.send', '{}', 'Email to the buyer',"
            " 'sent', ?, 1.0)",
            (account, message_id),
        )
        database.commit()


def test_graph_mail_push_of_a_message_atlas_sent_is_recorded_without_an_investigation(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    import time
    from contextlib import closing

    from atlas.store import db
    from tests.fakes.fake_microsoft import OutlookMail

    account = configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(product="mail", resource="me/messages", user_id="rep-guid", tenant_id="")
    binding_path.write_text(json.dumps(binding))
    fake_microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            "atlas-sent-one",
            "pilot-conversation",
            "rep@contoso.com",
            "Pilot terms",
            text="Atlas sent these pilot terms for the rep.",
            folder="sentitems",
        )
    )
    atlas_sent(account, "atlas-sent-one")
    raw = notification(
        resource="Users/rep-guid@tenant-one/Messages/atlas-sent-one",
        changeType="created",
        resourceData={"id": "atlas-sent-one", "@odata.etag": "v1"},
    )
    assert browser.post("/events/graph/" + ROUTE, json=raw).status_code == 202
    time.sleep(1)
    assert len(fake_openai.requests) == 1
    with closing(db.connect()) as database:
        receipts = database.execute(
            "SELECT admitted, task_id FROM proactive_observations "
            "WHERE source='graph.mail' AND resource='me/messages/atlas-sent-one'"
        ).fetchall()
    assert receipts and all(row == (1, None) for row in receipts)
    assert browser.post("/events/graph/" + ROUTE, json=raw).json()["duplicates"] == 1


def test_graph_lifecycle_reauthorizes_renews_and_recovers_without_model_noise(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from datetime import timedelta

    configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding["expires_at"] = clock().timestamp() + 1000
    fake_microsoft.answer(
        "PATCH",
        "/subscriptions/sub-calendar",
        {"id": "sub-calendar", "expirationDateTime": (clock() + timedelta(days=6)).isoformat()},
    )
    fake_microsoft.answer("POST", "/subscriptions/sub-calendar/reauthorize", {})
    binding_path.write_text(json.dumps(binding))
    lifecycle = notification(
        lifecycleEvent="reauthorizationRequired", resource=None, changeType=None, resourceData=None
    )
    assert browser.post("/events/graph/" + ROUTE, json=lifecycle).status_code == 202
    clock.now += timedelta(minutes=2)
    until = time.monotonic() + HANG_GUARD
    while not fake_microsoft.calls("/subscriptions/sub-calendar") and time.monotonic() < until:
        time.sleep(0.05)
    assert not fake_microsoft.calls("/subscriptions/sub-calendar/reauthorize")
    assert fake_microsoft.calls("/subscriptions/sub-calendar")
    assert "ImmutableId" in fake_microsoft.calls("/subscriptions/sub-calendar")[0].headers["prefer"]
    until = time.monotonic() + HANG_GUARD
    health: dict[str, Any] = {"state": "pending", "reason": "Recovery has not finished."}
    while time.monotonic() < until:
        health = next(
            entry
            for entry in rpc.call("source.list")["connections"]
            if entry["provider"] == "microsoft" and entry["product"] == "Calendar"
        )
        if health["state"] == "monitoring":
            break
        time.sleep(0.05)
    assert health["state"] == "monitoring", health["reason"]
    assert len(fake_openai.requests) == 1


def test_a_failed_reauthorization_is_retried_until_it_succeeds(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from datetime import timedelta

    def reauthorized() -> int:
        return len(fake_microsoft.calls("/subscriptions/sub-calendar/reauthorize"))

    def wait(predicate: Any) -> None:
        until = time.monotonic() + HANG_GUARD
        while not predicate():
            assert time.monotonic() < until
            time.sleep(0.05)

    configured(rpc, browser, fake_microsoft, fake_openai)
    fake_microsoft.answer(
        "POST",
        "/subscriptions/sub-calendar/reauthorize",
        {"error": {"code": "InternalServerError", "message": "Try again later."}},
        status=500,
    )
    lifecycle = notification(
        lifecycleEvent="reauthorizationRequired", resource=None, changeType=None, resourceData=None
    )
    assert browser.post("/events/graph/" + ROUTE, json=lifecycle).status_code == 202
    wait(lambda: reauthorized() == 1)
    time.sleep(0.6)
    assert reauthorized() == 1
    fake_microsoft.answer("POST", "/subscriptions/sub-calendar/reauthorize", {})
    clock.now += timedelta(minutes=2)
    wait(lambda: reauthorized() == 2)
    wait(
        lambda: (
            next(
                entry
                for entry in rpc.call("source.list")["connections"]
                if entry["provider"] == "microsoft" and entry["product"] == "Calendar"
            )["state"]
            == "monitoring"
        )
    )
    clock.now += timedelta(minutes=16)
    time.sleep(0.8)
    assert reauthorized() == 2


def test_a_restarted_calendar_window_does_not_announce_events_it_never_saw_change(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from contextlib import closing
    from datetime import timedelta

    from atlas.store import db

    def delta(*identifiers: str) -> None:
        fake_microsoft.answer(
            "GET",
            "/me/calendarView/delta",
            {
                "value": [{"id": identifier} for identifier in identifiers],
                "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/calendarView/delta"
                "?$deltatoken=next",
            },
        )

    def restarts() -> int:
        return sum(
            "startDateTime" in call.url.params
            for call in fake_microsoft.calls("/me/calendarView/delta")
        )

    delta()
    account = configured(rpc, browser, fake_microsoft, fake_openai)
    fake_microsoft.answer(
        "GET",
        "/me/events/event-later",
        {
            "id": "event-later",
            "subject": "Unrelated planning block",
            "start": {"dateTime": "2026-11-20T13:00:00", "timeZone": "UTC"},
            "end": {"dateTime": "2026-11-20T14:00:00", "timeZone": "UTC"},
            "isCancelled": False,
            "attendees": [],
        },
    )
    until = time.monotonic() + HANG_GUARD
    while restarts() < 1:
        assert time.monotonic() < until
        time.sleep(0.05)
    delta("event-one")
    fake_openai.reply("Read the moved review quietly.")
    graph_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert "Current customer review moved" in str(fake_openai.requests[-1]["input"])
    delta("event-one", "event-later")
    clock.now += timedelta(days=24)
    graph_tells_atlas(account, clock)
    until = time.monotonic() + HANG_GUARD
    while restarts() < 2:
        assert time.monotonic() < until
        time.sleep(0.05)
    time.sleep(1.2)
    with closing(db.connect()) as database:
        observed = database.execute(
            "SELECT resource FROM proactive_observations WHERE source='graph.calendar'"
        ).fetchall()
    assert observed == [("me/events/event-one",)]


def test_reordered_graph_notification_with_the_same_actual_state_does_not_repeat_a_card(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    import time

    configured(rpc, browser, fake_microsoft, fake_openai)
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Review moved",
                "text": "The current occurrence has been reviewed.",
                "category": "grow",
                "reason": "Current customer context supports the existing opportunity.",
                "open_item": an_open_item(),
            },
        )
    )
    assert browser.post("/events/graph/" + ROUTE, json=notification()).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    card = rpc.call("execution.list")["cards"][0]
    finished(rpc, card["id"])
    replay = notification(resourceData={"id": "event-one", "@odata.etag": "old-reordered-version"})
    assert browser.post("/events/graph/" + ROUTE, json=replay).status_code == 202
    time.sleep(1)
    assert len(fake_openai.requests) == 2
    assert len(rpc.call("execution.list")["cards"]) == 1


@pytest.mark.parametrize("deleted", [200, 500])
def test_rebinding_at_a_new_revision_deletes_the_superseded_subscription(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    deleted: int,
) -> None:
    import asyncio
    from contextlib import closing

    from atlas.connections.reach import Using
    from atlas.graph_event_setup import setup
    from atlas.integrations.graph_event_bindings import load
    from atlas.integrations.providers import Providers
    from atlas.store.db import connect

    account = configured(rpc, browser, fake_microsoft, fake_openai)
    fake_microsoft.answer("GET", "/me/events", {"value": []})
    fake_microsoft.answer("GET", "/me", {"id": "rep-guid"})
    fake_microsoft.answer(
        "POST", "/subscriptions", {"id": "sub-two", "expirationDateTime": "2026-10-15T15:00:00Z"}
    )
    fake_microsoft.answer("DELETE", "/subscriptions/sub-calendar", {}, status=deleted)
    callback = "https://atlas.test/events/graph/" + ROUTE
    with closing(connect()) as database:
        using = Using(database, Providers(fake_microsoft.provider()), clock)
        asyncio.run(setup(using, ROUTE, account, "calendar", "me/events", callback, "", 2))
    bound = load(ROUTE)
    assert bound is not None and (bound.subscription_id, bound.revision) == ("sub-two", 2)
    assert [call.method for call in fake_microsoft.calls("/subscriptions/sub-calendar")] == [
        "DELETE"
    ]


def test_an_outlook_meeting_wakes_atlas_shortly_before_it_starts_without_another_edit(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    starts = (clock() + timedelta(hours=2)).astimezone(UTC)
    fake_microsoft.answer(
        "GET",
        "/me/events/event-one",
        {
            "id": "event-one",
            "subject": "Buyer next step",
            "start": {"dateTime": starts.strftime("%Y-%m-%dT%H:%M:%S.0000000"), "timeZone": "UTC"},
            "end": {"dateTime": starts.strftime("%Y-%m-%dT%H:%M:%S.0000000"), "timeZone": "UTC"},
            "isCancelled": False,
            "attendees": [],
        },
    )
    fake_openai.reply("Invite recorded privately; preparation waits for its time.")
    assert browser.post("/events/graph/" + ROUTE, json=notification()).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    deadline = time.monotonic() + HANG_GUARD
    while any(
        task["status"] not in {"completed", "stopped"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("execution.list")["cards"] == []
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Buyer next step starts soon",
                "text": "The brief is ready.",
                "category": "grow",
                "reason": "The meeting advances the open deal.",
                "open_item": an_open_item(),
            },
        )
    )

    clock.now += timedelta(hours=1, minutes=50)

    wait_calls(rpc, fake_openai, 3)
    assert len(rpc.call("execution.list")["cards"]) == 1
    assert "approaching_meeting" in str(fake_openai.requests[2]["input"])


def test_a_quiet_subscription_is_renewed_before_it_lapses_without_any_notice(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    fake_microsoft.answer("GET", "/me/calendarView/delta", {"value": [], "@odata.deltaLink": "d1"})

    def first_read_done() -> bool:
        return any(
            entry["provider"] == "microsoft"
            and entry["product"] == "Calendar"
            and entry["last_observed_at"] is not None
            for entry in rpc.call("source.list")["connections"]
        )

    # The first read has finished: editing the binding mid-read would rightly end that read.
    deadline = time.monotonic() + HANG_GUARD
    while not first_read_done():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    reads = len(fake_microsoft.calls("/me/calendarView/delta"))
    fake_microsoft.answer(
        "PATCH",
        "/subscriptions/sub-calendar",
        {"id": "sub-calendar", "expirationDateTime": (clock() + timedelta(days=6)).isoformat()},
    )
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    # Within its last day, with no change and no notice.
    binding["expires_at"] = clock().timestamp() + 3600
    binding_path.write_text(json.dumps(binding))
    deadline = time.monotonic() + HANG_GUARD
    while json.loads(binding_path.read_text())["expires_at"] <= clock().timestamp() + 5 * 86400:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert fake_microsoft.calls("/subscriptions/sub-calendar")
    assert len(fake_microsoft.calls("/me/calendarView/delta")) == reads
    assert json.loads(binding_path.read_text())["expires_at"] > clock().timestamp() + 5 * 86400


def test_an_outlook_meeting_already_on_the_calendar_at_connect_wakes_atlas_before_it_starts(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    starts = (clock() + timedelta(hours=2)).astimezone(UTC)
    event: dict[str, Any] = {
        "id": "event-one",
        "subject": "Buyer next step",
        "start": {"dateTime": starts.strftime("%Y-%m-%dT%H:%M:%S.0000000"), "timeZone": "UTC"},
        "end": {"dateTime": starts.strftime("%Y-%m-%dT%H:%M:%S.0000000"), "timeZone": "UTC"},
        "isCancelled": False,
        "attendees": [],
    }
    fake_microsoft.answer("GET", "/me/calendarView", {"value": [event]})
    fake_microsoft.answer(
        "GET",
        "/me/calendarView/delta",
        {"value": [{"id": "event-one"}], "@odata.deltaLink": "https://graph.microsoft.com/d1"},
    )
    configured(rpc, browser, fake_microsoft, fake_openai)
    fake_microsoft.answer("GET", "/me/events/event-one", event)
    deadline = time.monotonic() + HANG_GUARD
    while not fake_microsoft.calls("/me/calendarView/delta"):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(0.6)
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Buyer next step starts soon",
                "text": "The brief is ready.",
                "category": "grow",
                "reason": "The meeting advances the open deal.",
                "open_item": an_open_item(),
            },
        )
    )

    clock.now += timedelta(hours=1, minutes=50)

    wait_calls(rpc, fake_openai, 2)
    assert "approaching_meeting" in str(fake_openai.requests[1]["input"])
