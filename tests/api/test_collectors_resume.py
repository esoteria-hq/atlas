"""A page of changes too long for one pass is read across passes from where the last stopped:
no item is read twice, and a slow page never stalls the source for good."""

import json
from collections import Counter
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import google_observers, graph_observers
from atlas.integrations.google_event_bindings import WHOLE_DRIVE
from atlas.store import db
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_google_events import ROUTE, configured
from tests.api.test_graph_events import graph_tells_atlas
from tests.api.test_graph_mail_catchup import application, bind, mail_health
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import DriveFile
from tests.waits import quiet_for, until

FILES = ("plan-a", "plan-b", "plan-c")


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_page_too_long_for_one_pass_resumes_where_it_stopped(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No time at all for a page: each pass reads one item, then keeps its place.
    monkeypatch.setattr(google_observers, "READ_FOR", 0.0)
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
                {"changeType": "file", "fileId": name, "file": {"version": "1"}} for name in FILES
            ],
        },
    )
    for name in FILES:
        fake_google.drive("rep@acme.com").add(
            DriveFile(name, name, "application/vnd.google-apps.document", text=f"{name} changed.")
        )
    for _ in FILES:
        fake_openai.reply("A plan changed; nothing for the user.")

    configured(rpc, browser, fake_google, fake_openai, "drive", [WHOLE_DRIVE])
    wait_calls(rpc, fake_openai, 1 + len(FILES))

    def kept() -> int:
        with closing(db.connect()) as database:
            return database.execute(
                "SELECT count(*) FROM proactive_observations WHERE source = 'google.drive'"
            ).fetchone()[0]

    until(lambda: kept() >= len(FILES))
    assert quiet_for(1, lambda: kept() > len(FILES))
    reads = Counter(
        name
        for call in fake_google.calls("www.googleapis.com")
        for name in FILES
        if call.url.path.startswith("/drive/v3/files/" + name)
    )
    assert set(reads) == set(FILES) and len(set(reads.values())) == 1, reads


def test_a_notice_channel_google_refuses_waits_its_back_off_before_it_is_asked_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/primary/events/watch",
        {"error": {"code": 403, "message": "Push notifications are not allowed."}},
        status=403,
    )
    configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    bound = paths.credentials_dir() / ("google-event-" + ROUTE + ".json")
    binding = json.loads(bound.read_text())
    binding["callback_url"] = "https://atlas.example.com/events/google/" + ROUTE
    bound.write_text(json.dumps(binding))

    def asked() -> int:
        return sum(
            call.url.path.endswith("/events/watch")
            for call in fake_google.calls("www.googleapis.com")
        )

    # Asked once, then waiting the minute's back-off on the test's unmoving clock.
    until(lambda: asked() >= 1)
    assert quiet_for(3, lambda: asked() > 1)


def test_an_outlook_page_too_long_for_one_pass_resumes_where_it_stopped(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No time at all for a page: each pass reads one message, then keeps its place.
    monkeypatch.setattr(graph_observers, "READ_FOR", 0.0)
    messages = ("po-a", "po-b", "po-c")
    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as outlook,
        outlook.websocket_connect("/ws") as socket,
    ):
        outlook_rpc = Rpc(socket)
        account = connect_microsoft(outlook_rpc, outlook, fake_microsoft, "dana@contoso.com")
        wait_calls(outlook_rpc, fake_openai, 1)
        bind(account)
        until(lambda: mail_health(outlook_rpc)["state"] == "monitoring")
        for _ in messages:
            fake_openai.reply("A PO arrived; nothing for the user.")
        fake_microsoft.mailbox("dana@contoso.com").add(
            *(
                OutlookMail(
                    name,
                    name + "-thread",
                    "buyer@contoso.com",
                    "PO " + name,
                    text="The signed PO.",
                    received=clock().isoformat(),
                )
                for name in messages
            )
        )
        graph_tells_atlas(account, clock)

        def kept() -> int:
            with closing(db.connect()) as database:
                return database.execute(
                    "SELECT count(*) FROM proactive_observations WHERE source = 'graph.mail'"
                ).fetchone()[0]

        until(lambda: kept() >= len(messages))
        assert quiet_for(1, lambda: kept() > len(messages))
        reads = Counter(
            name for name in messages for _ in fake_microsoft.calls("/me/messages/" + name)
        )
        # A message read again on a later pass would be read more often than the last one.
        assert set(reads) == set(messages) and len(set(reads.values())) == 1, reads


def test_two_outlook_subscriptions_share_one_passs_time_so_neither_is_cut_off(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # ESO-384 review: each subscription had its own reading time inside the one step, so the
    # second began with too little left, was cut off and lost its place, every pass.
    import asyncio
    import logging

    from atlas.api import graph_current, source_observers
    from atlas.store import source_wakes
    from tests.api.test_graph_events import ROUTE as FIRST
    from tests.api.test_graph_events import SECRET

    second = "e" * 32
    monkeypatch.setattr(source_observers, "STEP_WITHIN", 4.0)
    monkeypatch.setattr(graph_observers, "READ_FOR", 2.0)
    looked: list[tuple[str, str]] = []

    class SlowForTheReader:
        """`graph_current` as the reader sees it: its reads are slow and counted; a Wake-up's own
        read of the message is neither."""

        def __getattr__(self, name: str) -> Any:
            return getattr(graph_current, name)

        async def snapshot(self, reach: Any, bound: Any, resource: str) -> dict[str, Any]:
            await asyncio.sleep(0.6)
            context = await graph_current.snapshot(reach, bound, resource)
            looked.append((bound.subscription_id, resource))
            return context

    monkeypatch.setattr(graph_observers, "graph_current", SlowForTheReader())
    messages = tuple("po-" + letter for letter in "abcde")
    fake_openai.reply("Connection assessed quietly.")
    caplog.set_level(logging.WARNING, logger="atlas.api.source_observers")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as outlook,
        outlook.websocket_connect("/ws") as socket,
    ):
        outlook_rpc = Rpc(socket)
        account = connect_microsoft(outlook_rpc, outlook, fake_microsoft, "dana@contoso.com")
        wait_calls(outlook_rpc, fake_openai, 1)
        bind(account)
        (paths.credentials_dir() / ("graph-event-" + second + ".json")).write_text(
            json.dumps(
                {
                    "connection_id": account,
                    "resource": "me/messages",
                    "product": "mail",
                    "client_state": SECRET,
                    "subscription_id": "sub-mail-two",
                    "revision": 1,
                    "notification_url": "https://atlas.test/events/graph/" + second,
                    "expires_at": 1999999999,
                    "tenant_id": "tenant-one",
                }
            )
        )
        until(lambda: mail_health(outlook_rpc)["state"] == "monitoring")
        for _ in range(len(messages) * 2):
            fake_openai.reply("A PO arrived; nothing for the user.")
        fake_microsoft.mailbox("dana@contoso.com").add(
            *(
                OutlookMail(
                    name,
                    name + "-thread",
                    "buyer@contoso.com",
                    "PO " + name,
                    text="The signed PO.",
                    received=clock().isoformat(),
                )
                for name in messages
            )
        )
        looked.clear()
        with closing(db.connect()) as database:
            for route in (FIRST, second):
                source_wakes.wake(database, account, "graph:" + route + ":1", clock().timestamp())

        def cut_off() -> list[str]:
            return [r.getMessage() for r in caplog.records if "was cut off" in r.getMessage()]

        until(lambda: cut_off() or len(set(looked)) >= len(messages) * 2)
        assert not cut_off(), cut_off()
        assert quiet_for(1, lambda: len(looked) > len(messages) * 2), Counter(looked)
        counts = Counter(looked)
        assert set(counts.values()) == {1}, counts
