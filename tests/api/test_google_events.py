"""Scoped Google provider changes reach direct Atlas through the normal observer and socket."""

import json
import shutil
import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations import google_channel_bindings as channels
from atlas.integrations.tokens import write_private
from atlas.source_event_route import MOST_BYTES
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import DriveFile
from tests.waits import HANG_GUARD
from tests.waits import until as wait_until

ROUTE = "d" * 32


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def configured(
    rpc: Rpc,
    browser: TestClient,
    google: FakeGoogle,
    model: FakeOpenAI,
    product: str,
    resources: list[str],
) -> str:
    model.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, google, "rep@acme.com")
    wait_calls(rpc, model, 1)
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("google-event-" + ROUTE + ".json")).write_text(
        json.dumps(
            {"connection_id": account, "product": product, "resources": resources, "revision": 1}
        )
    )
    return account


def wait_watches(google: FakeGoogle, count: int) -> None:
    import time

    deadline = time.monotonic() + HANG_GUARD
    while (
        len(
            [
                call
                for call in google.calls("gmail.googleapis.com")
                if call.url.path.endswith("/watch")
            ]
        )
        < count
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def calendar_tells_atlas(account: str, clock: MovableClock) -> None:
    """The calendar channel's notice as its route hands it on: the calendar is read now."""
    from contextlib import closing

    from atlas.api.google_observers import position_key
    from atlas.store import db, source_wakes

    with closing(db.connect()) as database:
        source_wakes.wake(database, account, position_key(ROUTE, "primary"), clock().timestamp())


def useful(model: FakeOpenAI, title: str) -> None:
    model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": title,
                "text": "The updated evidence advances the pending work.",
                "category": "answer",
                "reason": "Useful work is ready for review.",
                "open_item": an_open_item(),
            },
        )
    )


def calendar_read(google: FakeGoogle) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not any(call.url.path.endswith("/events") for call in google.calls("www.googleapis.com")):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.6)


def test_meetings_already_on_the_calendar_when_it_is_first_read_wake_nothing(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    for number in range(3):
        fake_google.calendar("rep@acme.com").add(
            Event(
                f"standing-{number}",
                "Standing meeting",
                clock() + timedelta(days=number + 1),
                clock() + timedelta(days=number + 1, hours=1),
            )
        )
    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])

    calendar_read(fake_google)

    # The connection's own review looked at the account; the first read only learns where it is.
    assert len(fake_openai.requests) == 1
    assert rpc.call("execution.list")["cards"] == []


def test_calendar_current_invitation_reaches_atlas_with_occurrence_and_attendee_context(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    fake_google.calendar("rep@acme.com").add(
        Event(
            "deal-call",
            "Buyer diligence",
            clock() + timedelta(hours=2),
            clock() + timedelta(hours=3),
            attendees=[("buyer@acme.com", "accepted")],
            description="Review the updated PO before this meeting.",
        )
    )
    useful(fake_openai, "Meeting preparation ready")
    calendar_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    assert finished(rpc, cards[0]["id"])["origin"]["kind"] == "event"
    assert "Review the updated PO" in str(fake_openai.requests[1]["input"])
    assert "accepted" in str(fake_openai.requests[1]["input"])
    assert rpc.call("session.list")["sessions"] == []


def test_drive_changes_read_selected_current_document_and_ignore_unselected_files(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes/startPageToken", {"startPageToken": "1"}
    )
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        "/drive/v3/changes",
        {
            "newStartPageToken": "2",
            "changes": [
                {"fileId": "proposal", "file": {"version": "2"}},
                {"fileId": "private-other", "file": {"version": "3"}},
            ],
        },
    )
    fake_google.drive("rep@acme.com").add(
        DriveFile(
            "proposal",
            "Current proposal",
            "application/vnd.google-apps.document",
            text="The customer approved phase two.",
        )
    )
    configured(rpc, browser, fake_google, fake_openai, "drive", ["proposal"])
    useful(fake_openai, "Proposal update ready")
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    finished(rpc, cards[0]["id"])
    assert "customer approved phase two" in str(fake_openai.requests[1]["input"])
    reads = [str(call.url) for call in fake_google.calls("www.googleapis.com")]
    assert not any("files/private-other" in read for read in reads)


def test_the_whole_drive_feed_covers_shared_drives_and_skips_a_drives_own_change(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    from atlas.integrations.google_event_bindings import WHOLE_DRIVE

    fake_google.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes/startPageToken", {"startPageToken": "1"}
    )
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        "/drive/v3/changes",
        {
            "newStartPageToken": "2",
            "changes": [
                # A shared drive's own change names the drive, not a file.
                {"changeType": "drive", "driveId": "0AShared", "removed": False},
                {"changeType": "file", "fileId": "team-plan", "file": {"version": "4"}},
            ],
        },
    )
    fake_google.drive("rep@acme.com").add(
        DriveFile(
            "team-plan",
            "Team plan in the shared drive",
            "application/vnd.google-apps.document",
            text="The buyer moved the signing to Friday.",
        )
    )
    configured(rpc, browser, fake_google, fake_openai, "drive", [WHOLE_DRIVE])
    useful(fake_openai, "Shared drive update ready")
    wait_calls(rpc, fake_openai, 2)
    assert "signing to Friday" in str(fake_openai.requests[1]["input"])
    feed = [
        call.url
        for call in fake_google.calls("www.googleapis.com")
        if call.url.path.startswith("/drive/v3/changes")
    ]
    assert all(url.params.get("supportsAllDrives") == "true" for url in feed)
    assert all(
        url.params.get("includeItemsFromAllDrives") == "true"
        for url in feed
        if url.path != "/drive/v3/changes/startPageToken"
    )


GMAIL_CALLBACK = "https://atlas.example/events/google/" + ROUTE
GMAIL_SENDER = "atlas-push@atlas-project.iam.gserviceaccount.com"
MAILBOX = "rep@acme.com"  # allow-word: rep - the fixture's mailbox, as gmail_door binds it


def gmail_door(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> tuple[str, str]:
    """rep@acme.com connected, its mailbox bound to the Pub/Sub door: (callback, push sender)."""
    model.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, google, "rep@acme.com")
    wait_calls(rpc, model, 1)
    google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/watch",
        {"historyId": "4410923", "expiration": str(int((clock().timestamp() + 86400) * 1000))},
    )
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("google-event-" + ROUTE + ".json")).write_text(
        json.dumps(
            {
                "connection_id": account,
                "product": "gmail",
                "resources": ["rep@acme.com"],
                "revision": 1,
                "callback_url": GMAIL_CALLBACK,
                "topic": "projects/atlas-project/topics/mail",
                "service_account": GMAIL_SENDER,
            }
        )
    )
    return GMAIL_CALLBACK, GMAIL_SENDER


def pubsub_push(data: dict[str, Any], message_id: str, clock: MovableClock) -> dict[str, Any]:
    """The push body as Pub/Sub sends it, both spellings of its message fields included."""
    import base64

    encoded = base64.b64encode(json.dumps(data).encode()).decode()
    message = {"data": encoded, "messageId": message_id, "publishTime": clock().isoformat()}
    return {
        "subscription": "projects/atlas-project/subscriptions/mail",
        "message": {
            **message,
            "message_id": message_id,
            "publish_time": message["publishTime"],
            "attributes": {},
        },
    }


def test_authenticated_gmail_pubsub_wakes_history_and_duplicate_notice_does_not_duplicate_work(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import base64

    from tests.api.google_push_tokens import token
    from tests.fakes.google_data import Mail

    callback, sender = gmail_door(rpc, browser, fake_google, fake_openai, clock)
    useful(fake_openai, "Customer reply ready")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "approval-thread",
            sender="buyer@acme.com",
            subject="Approval",
            text="The PO has been signed. Please prepare the next stage.",
            received=int(clock().timestamp() * 1000),
        )
    )
    # Gmail's push writes historyId as a JSON number, unlike its API's string history ids.
    encoded = base64.b64encode(
        json.dumps({"emailAddress": "rep@acme.com", "historyId": 4410924}).encode()
    ).decode()
    payload = {
        "subscription": "projects/atlas-project/subscriptions/mail",
        "message": {"messageId": "notice-1", "publishTime": clock().isoformat(), "data": encoded},
    }
    authorization = {"Authorization": "Bearer " + token(fake_google, callback, sender)}
    response = browser.post("/events/google/" + ROUTE, json=payload, headers=authorization)
    assert response.status_code == 202
    # New mail may answer offered times: their job is due at once (live-test-fixes 09).
    from contextlib import closing

    from atlas.store import offers
    from atlas.store.db import connect

    with closing(connect()) as database:
        due = database.execute("SELECT next_run_at FROM jobs WHERE id = ?", (offers.JOB,))
        assert due.fetchone()[0] <= clock().timestamp()
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    finished(rpc, cards[0]["id"])
    assert "PO has been signed" in str(fake_openai.requests[1]["input"])
    assert browser.post("/events/google/" + ROUTE, json=payload, headers=authorization).json()[
        "duplicate"
    ]
    assert len(rpc.call("execution.list")["cards"]) == 1
    bad = {
        "Authorization": "Bearer "
        + token(fake_google, callback, "other@atlas-project.iam.gserviceaccount.com")
    }
    assert browser.post("/events/google/" + ROUTE, json=payload, headers=bad).status_code == 401
    too_large = b"x" * (MOST_BYTES + 1)
    assert (
        browser.post("/events/google/" + ROUTE, content=too_large, headers=authorization)
    ).status_code == 413
    wait_watches(fake_google, 1)

    def reads() -> int:
        return sum(
            not call.url.path.endswith("/watch")
            for call in fake_google.calls("gmail.googleapis.com")
        )

    time.sleep(0.6)
    before = reads()
    clock.now += timedelta(days=1, seconds=1)
    fake_google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/watch",
        {"historyId": "4410924", "expiration": str(int((clock().timestamp() + 7 * 86400) * 1000))},
    )
    wait_watches(fake_google, 2)
    # Renewing the watch reads no mail: a day with no notice earns one read anyway, no more.
    wait_until(lambda: reads() == before + 1)
    time.sleep(0.6)
    assert reads() == before + 1


def test_a_gmail_push_as_google_sends_it_is_accepted(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.google_push_tokens import token

    callback, sender = gmail_door(rpc, browser, fake_google, fake_openai, clock)
    # A number for historyId, a field Google may add later, and Google's clock a little ahead.
    notice = {"emailAddress": "rep@acme.com", "historyId": 4410925, "labelIds": ["INBOX"]}
    authorization = {
        "Authorization": "Bearer " + token(fake_google, callback, sender, issued_ahead=5)
    }
    response = browser.post(
        "/events/google/" + ROUTE,
        json=pubsub_push(notice, "notice-as-sent", clock),
        headers=authorization,
    )
    assert response.status_code == 202


def test_approaching_meeting_wakes_once_without_another_calendar_edit(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_google.calendar("rep@acme.com").add(
        Event(
            "due-call",
            "Buyer next step",
            clock() + timedelta(hours=2),
            clock() + timedelta(hours=3),
        )
    )
    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    assert rpc.call("execution.list")["cards"] == []
    useful(fake_openai, "Meeting starts soon")
    clock.now += timedelta(hours=1, minutes=50)
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    finished(rpc, cards[0]["id"])
    assert any(
        "approaching_meeting" in str(request["input"]) for request in fake_openai.requests[1:]
    )


def test_calendar_channel_token_and_resource_identity_wake_current_change_once(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    fake_google.calendar("rep@acme.com").add(
        Event("watched", "Buyer call", clock() + timedelta(hours=4), clock() + timedelta(hours=5))
    )
    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/primary/events/watch",
        {
            "resourceId": "calendar-resource",
            "expiration": str(int((clock().timestamp() + 86400) * 1000)),
        },
    )
    binding_file = paths.credentials_dir() / ("google-event-" + ROUTE + ".json")
    binding = json.loads(binding_file.read_text())
    binding["callback_url"] = "https://atlas.example/events/google/" + ROUTE
    binding_file.write_text(json.dumps(binding))
    deadline = time.monotonic() + HANG_GUARD
    while not (
        watches := [
            call
            for call in fake_google.calls("www.googleapis.com")
            if call.url.path.endswith("/events/watch")
        ]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    watch = watches[0].body
    assert watch is not None
    headers = {
        "X-Goog-Channel-Id": watch["id"],
        "X-Goog-Channel-Token": watch["token"],
        "X-Goog-Resource-Id": "calendar-resource",
        "X-Goog-Message-Number": "2",
        "X-Goog-Resource-State": "exists",
    }
    assert (
        browser.post(
            "/events/google/" + ROUTE, headers={**headers, "X-Goog-Resource-Id": "wrong"}
        ).status_code
        == 401
    )
    fake_google.calendar("rep@acme.com").move(
        "watched", clock() + timedelta(hours=6), clock() + timedelta(hours=7)
    )
    useful(fake_openai, "Meeting moved")
    assert browser.post("/events/google/" + ROUTE, headers=headers).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    finished(rpc, cards[0]["id"])
    assert browser.post("/events/google/" + ROUTE, headers=headers).json()["duplicate"]
    # A state Google's tables don't list (Drive's own example says "changed") still wakes Atlas.
    changed = {**headers, "X-Goog-Message-Number": "3", "X-Goog-Resource-State": "changed"}
    assert browser.post("/events/google/" + ROUTE, headers=changed).status_code == 202
    assert watch["token"] not in str(fake_openai.requests)
    rpc.call("connection.remove", {"connection_id": binding["connection_id"]})
    assert browser.post("/events/google/" + ROUTE, headers=headers).status_code == 404


def test_expired_calendar_sync_recovers_current_occurrence_without_replaying_unchanged_invites(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_google.calendar("rep@acme.com").add(
        Event(
            "rescheduled",
            "Contract review",
            clock() + timedelta(hours=4),
            clock() + timedelta(hours=5),
        )
    )
    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    fake_google.calendar("rep@acme.com").forget_sync()
    fake_google.calendar("rep@acme.com").move(
        "rescheduled", clock() + timedelta(days=2), clock() + timedelta(days=2, hours=1)
    )
    useful(fake_openai, "Current meeting move ready")
    calendar_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    finished(rpc, cards[0]["id"])
    calls = [
        call
        for call in fake_google.calls("www.googleapis.com")
        if call.url.path.endswith("/events")
    ]
    assert any("syncToken" in call.url.params for call in calls)
    assert any("timeMin" in call.url.params and "timeMax" in call.url.params for call in calls)
    assert all(call.url.params.get("singleEvents") == "true" for call in calls)
    calendar_tells_atlas(account, clock)
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_a_new_binding_revision_stops_the_superseded_calendar_channel(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/primary/events/watch",
        {
            "resourceId": "calendar-resource",
            "expiration": str(int((clock().timestamp() + 86400) * 1000)),
        },
    )
    fake_google.answer("POST", "www.googleapis.com", "/calendar/v3/channels/stop", {})
    binding_file = paths.credentials_dir() / ("google-event-" + ROUTE + ".json")
    binding = json.loads(binding_file.read_text())
    binding["callback_url"] = "https://atlas.example/events/google/" + ROUTE
    binding_file.write_text(json.dumps(binding))

    def requests(path: str) -> list[Any]:
        return [
            call.body
            for call in fake_google.calls("www.googleapis.com")
            if call.url.path.endswith(path)
        ]

    def until(path: str, count: int) -> list[Any]:
        deadline = time.monotonic() + HANG_GUARD
        while len(found := requests(path)) < count:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        return found

    [first] = until("/events/watch", 1)
    # The engine keeps the channel only after its watch answers and the binding is still the one
    # it read; a revision written before then refuses that pass, which backs off a minute.
    deadline = time.monotonic() + HANG_GUARD
    while first["id"] not in {channel.id for channel in channels.for_route(ROUTE)}:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    binding["revision"] = 2
    binding_file.write_text(json.dumps(binding))
    clock.now += timedelta(minutes=1)
    until("/events/watch", 2)
    [stopped] = until("/channels/stop", 1)
    assert stopped == {"id": first["id"], "resourceId": "calendar-resource"}


def test_a_quiet_calendars_channel_is_renewed_before_it_lapses_without_any_change(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/primary/events/watch",
        {
            "resourceId": "calendar-resource",
            "expiration": str(int((clock().timestamp() + 86400) * 1000)),
        },
    )
    binding_file = paths.credentials_dir() / ("google-event-" + ROUTE + ".json")
    binding = json.loads(binding_file.read_text())
    binding["callback_url"] = "https://atlas.example/events/google/" + ROUTE
    binding_file.write_text(json.dumps(binding))

    def watches() -> int:
        return sum(
            call.url.path.endswith("/events/watch")
            for call in fake_google.calls("www.googleapis.com")
        )

    def until(count: int) -> None:
        deadline = time.monotonic() + HANG_GUARD
        while watches() < count:
            assert time.monotonic() < deadline
            time.sleep(0.02)

    def reads() -> int:
        return sum(call.method == "GET" for call in fake_google.calls("www.googleapis.com"))

    until(1)
    before = reads()
    # Inside the channel's last hour, with no change and no notice: renewing it reads nothing
    # beyond the one read the quiet spell earns (`quiet_sources`).
    clock.now += timedelta(hours=23, minutes=30)
    until(2)
    assert reads() == before + 1


def test_an_approaching_meeting_with_a_brief_wakes_nothing_more(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from tests.api.document_records import work

    fake_google.calendar("rep@acme.com").add(
        Event(
            "due-call",
            "Buyer next step",
            clock() + timedelta(hours=2),
            clock() + timedelta(hours=3),
        )
    )
    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    brief = work("chat", "Pre-meeting brief: Buyer next step", clock())
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO meetings(id,connection_id,calendar_id,event_id,snapshot) "
            "VALUES('m1',?,'primary','due-call','{}')",
            (account,),
        )
        database.execute(
            "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,created_at,task_id,"
            "skill_id,skill_version,body) VALUES('b1','pre','m1:first','m1','2026-10-09',"
            "'Pre-meeting brief: Buyer next step',?,?,'s','1','Words')",
            (clock().timestamp(), brief.id),
        )
        database.commit()
    asked = len(fake_openai.requests)
    clock.now += timedelta(hours=1, minutes=50)
    time.sleep(1.5)
    woke = [r for r in fake_openai.requests[asked:] if "approaching_meeting" in str(r["input"])]
    assert woke == []
    assert rpc.call("execution.list")["cards"] == []


def google_refusals() -> list[str]:
    from contextlib import closing

    from atlas.store import notices
    from atlas.store.db import connect

    with closing(connect()) as database:
        return [refusal.reason for refusal in notices.rejected(database, providers=("google",))]


def test_a_genuine_gmail_push_is_redelivered_not_refused_when_googles_certificates_wont_download(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from tests.api.google_push_tokens import certificates_time_out, token

    callback, sender = gmail_door(rpc, browser, fake_google, fake_openai, clock)
    certificates_time_out(fake_google)
    notice = {"emailAddress": MAILBOX, "historyId": 4410926}
    authorization = {"Authorization": "Bearer " + token(fake_google, callback, sender)}
    response = browser.post(
        "/events/google/" + ROUTE,
        json=pubsub_push(notice, "notice-unchecked", clock),
        headers=authorization,
    )
    assert response.status_code == 503, response.text
    assert google_refusals() == [], "a notice Atlas couldn't check was counted as forged"
    assert "Google's signing certificates" in caplog.text
    assert "ConnectTimeout" in caplog.text


def test_a_gmail_push_is_checked_with_the_last_good_certificates_while_a_download_fails(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.google_push_tokens import certificates_time_out, token

    callback, sender = gmail_door(rpc, browser, fake_google, fake_openai, clock)

    def push(message_id: str, history: int, sender: str = sender) -> int:
        notice = {"emailAddress": MAILBOX, "historyId": history}
        return browser.post(
            "/events/google/" + ROUTE,
            json=pubsub_push(notice, message_id, clock),
            headers={"Authorization": "Bearer " + token(fake_google, callback, sender)},
        ).status_code

    assert push("fresh", 4410927) == 202
    tried = certificates_time_out(fake_google)
    clock.now += timedelta(minutes=10)
    assert push("stale", 4410928) == 202
    assert push("stale-again", 4410929) == 202
    assert len(tried) == 1, "a failed download is tried again for every notice"
    assert push("forged", 4410930, "other@atlas-project.iam.gserviceaccount.com") == 401
    clock.now += timedelta(days=1)
    assert push("too-stale", 4410931) == 503
    assert google_refusals() == ["bad Pub/Sub identity"]


@pytest.mark.parametrize("product", ["chat", "meet"])
def test_a_chat_or_meet_binding_an_older_atlas_saved_wakes_nothing_and_goes_with_its_account(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    product: str,
) -> None:
    account = configured(rpc, browser, fake_google, fake_openai, product, ["spaces/AAAA"])
    assert browser.post("/events/google/" + ROUTE, json={}).is_client_error
    [google] = [c for c in rpc.call("connection.list")["connections"] if c["id"] == account]
    assert google["state"] == "connected"
    rpc.call("connection.remove", {"connection_id": account})
    assert rpc.call("connection.list")["connections"] == []
    assert len(fake_openai.requests) == 1
    assert list(paths.credentials_dir().glob("google-event-*.json")) == []


@pytest.mark.parametrize("product", ["chat", "meet"])
def test_a_sealed_chat_or_meet_binding_goes_with_its_account_and_one_that_wont_open_stays(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    product: str,
) -> None:
    account = configured(rpc, browser, fake_google, fake_openai, product, ["spaces/AAAA"])
    binding = paths.credentials_dir() / ("google-event-" + ROUTE + ".json")
    write_private(
        binding,
        {"connection_id": account, "product": product, "resources": ["spaces/AAAA"], "revision": 1},
    )
    unreadable = paths.credentials_dir() / ("google-event-" + "e" * 32 + ".json")
    shutil.copyfile(binding, unreadable)  # sealed under another name, so it won't open here
    kept = unreadable.read_bytes()

    rpc.call("connection.remove", {"connection_id": account})

    assert rpc.call("connection.list")["connections"] == []
    assert not binding.exists()
    assert unreadable.read_bytes() == kept
