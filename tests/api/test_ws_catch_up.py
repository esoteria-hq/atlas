"""Catching up over /ws: replay after a dropped socket, and two clients live on one session."""

from collections.abc import Generator
from contextlib import contextmanager

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from atlas.api.app import create_app
from atlas.api.event_buffers import EventBuffers
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_two_clients_on_one_session_each_receive_every_event_of_the_others_run(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews ", "in March.")
    fake_openai.reply("It moved ", "to April.")
    session_id = rpc.call("session.create")["session_id"]
    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        other.call("session.resume", {"session_id": session_id})

        first_run = rpc.submit(session_id, "How is Acme doing?")
        first_run_seen_by_other = other.events_until_complete()
        second_run = other.submit(session_id, "Did the renewal move?")
        second_run_seen_by_first = rpc.events_until_complete()

    assert first_run_seen_by_other == first_run
    assert second_run_seen_by_first == second_run
    assert [(event["seq"], event["type"]) for event in first_run + second_run] == [
        (1, "message.delta"),
        (2, "message.delta"),
        (3, "message.complete"),
        (4, "message.delta"),
        (5, "message.delta"),
        (6, "message.complete"),
    ]


def test_when_one_client_drops_mid_reply_the_other_follows_the_run_to_its_end(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme ", hold, "renews ", "in March.")
    session_id = rpc.call("session.create")["session_id"]
    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        other.call("session.resume", {"session_id": session_id})
        rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
        other.event()
        hold.wait_reached()
    hold.release()

    events = rpc.events_until_complete()

    assert [event["seq"] for event in events] == [1, 2, 3, 4]
    assert events[-1]["payload"]["text"] == "Acme renews in March."


def test_a_client_joining_an_edits_run_sees_the_edited_text_and_the_reply_so_far(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("Initech ", hold, "signs on Friday.")
    session_id = rpc.call("session.create")["session_id"]
    first = rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    rpc.events_until_complete()
    rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "How is Initech doing?",
            "truncate_before_message_id": first["message_id"],
            "confirm_truncate": True,
        },
    )
    rpc.event()
    hold.wait_reached()

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": session_id})
    hold.release()
    rpc.events_until_complete()

    assert joined["inflight"] == {
        "prompt": "How is Initech doing?",
        "text": "Initech ",
        "parts": [{"kind": "text", "text": "Initech "}],
        "waiting": None,
        "call_ids": [],
        "status_line": None,
        "on_cloud_computer": False,
        "comeback": None,
    }


def test_a_client_dropped_mid_reply_catches_up_on_exactly_what_it_missed(
    fake_openai: FakeOpenAI, client: TestClient
) -> None:
    dropped, missed = Hold(), Hold()
    fake_openai.reply("Acme ", dropped, "renews ", "in ", missed, "March.")
    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        created = rpc.call("session.create")
        session_id = created["session_id"]
        rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
        seen = rpc.event()
        dropped.wait_reached()
    dropped.release()
    missed.wait_reached()

    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        caught_up = rpc.call(
            "session.events.since",
            {"session_id": session_id, "epoch": created["epoch"], "last_seen": seen["seq"]},
        )
        missed.release()
        live = rpc.events_until_complete()

    assert caught_up == {
        "events": [
            {
                "type": "message.delta",
                "session_id": session_id,
                "seq": 2,
                "payload": {"text": "renews "},
            },
            {
                "type": "message.delta",
                "session_id": session_id,
                "seq": 3,
                "payload": {"text": "in "},
            },
        ],
        "latest_seq": 3,
        "truncated": False,
        "epoch": created["epoch"],
    }
    assert [(event["seq"], event["type"]) for event in live] == [
        (4, "message.delta"),
        (5, "message.complete"),
    ]
    assert live[-1]["payload"]["text"] == "Acme renews in March."


def test_a_client_further_behind_than_the_replay_buffer_reaches_is_told_to_reload(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("One, ", "two, ", "three, ", "four.")
    with _engine(fake_openai, clock, EventBuffers(replay_events=3)) as rpc:
        created = rpc.call("session.create")
        session_id = created["session_id"]
        rpc.submit(session_id, "Count to four")

        too_far = _events_since(rpc, created, last_seen=1)
        near_enough = _events_since(rpc, created, last_seen=2)

    assert too_far == {"events": [], "latest_seq": 5, "truncated": True, "epoch": created["epoch"]}
    assert [event["seq"] for event in near_enough["events"]] == [3, 4, 5]
    assert near_enough["truncated"] is False


def test_the_replay_buffer_drops_its_oldest_events_once_over_its_byte_bound(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hold = Hold()
    # Each delta's frame is a little over 400 bytes, so two deltas fit in 1,000 and a third
    # pushes out the first.
    fake_openai.reply("x" * 300, "y" * 300, "z" * 300, hold, "!")
    with _engine(fake_openai, clock, EventBuffers(replay_bytes=1_000)) as rpc:
        created = rpc.call("session.create")
        rpc.call("prompt.submit", {"session_id": created["session_id"], "text": "Shout"})
        seen = [rpc.event() for _ in range(3)]
        hold.wait_reached()

        too_far = _events_since(rpc, created, last_seen=0)
        near_enough = _events_since(rpc, created, last_seen=1)
        hold.release()
        rpc.events_until_complete()

    assert too_far["truncated"] is True
    assert near_enough["events"] == seen[1:]
    assert near_enough["truncated"] is False


def test_a_client_that_stops_reading_is_disconnected_and_catches_up_by_replay(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    started, finish = Hold(), Hold()
    fake_openai.reply(started, "One, ", "two, ", "three, ", "four, ", finish, "five.")
    app = _StalledSends(
        create_app(
            openai=fake_openai.client(), clock=clock, event_buffers=EventBuffers(outbox_events=2)
        )
    )
    with rep_client(app) as client:
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            created = rpc.call("session.create")
            rpc.call("prompt.submit", {"session_id": created["session_id"], "text": "Count"})
            stalled = app.stall()
            started.release()
            finish.wait_reached()
            stalled.release()
            seen: list[Json] = []
            with pytest.raises(WebSocketDisconnect) as dropped:
                while True:
                    seen.append(rpc.event())

        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            caught_up = _events_since(rpc, created, last_seen=seen[-1]["seq"] if seen else 0)
            finish.release()
            live = rpc.events_until_complete()

    assert dropped.value.code == 1013
    # The four deltas that overflowed the outbox.
    assert [event["seq"] for event in seen + caught_up["events"]] == [1, 2, 3, 4]
    assert [event["seq"] for event in live] == [5, 6]
    assert live[-1]["payload"]["text"] == "One, two, three, four, five."


class _StalledSends:
    """The engine behind a network that, once stalled, holds every frame it sends until released.

    So a client looks as if it stopped reading while the engine keeps publishing.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self._stall: Hold | None = None

    def stall(self) -> Hold:
        self._stall = Hold()
        return self._stall

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def stalled_send(message: Message) -> None:
            if message["type"] == "websocket.send" and self._stall is not None:
                await self._stall.reach()
            await send(message)

        await self._app(scope, receive, stalled_send)


def test_after_a_restart_a_client_that_saw_every_event_carries_on_without_reloading(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("It moved to April.")
    with _engine(fake_openai, clock) as rpc:
        before = rpc.call("session.create")
        seen = rpc.submit(before["session_id"], "How is Acme doing?")

    with _engine(fake_openai, clock) as rpc:
        after = _events_since(rpc, before, last_seen=seen[-1]["seq"])
        next_run = rpc.submit(before["session_id"], "Did the renewal move?")

    assert after == {"events": [], "latest_seq": 2, "truncated": False, "epoch": before["epoch"]}
    assert [(event["seq"], event["type"]) for event in next_run] == [
        (3, "message.delta"),
        (4, "message.complete"),
    ]


def test_after_a_restart_a_client_that_missed_an_event_is_told_to_reload(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in March.")
    with _engine(fake_openai, clock) as rpc:
        before = rpc.call("session.create")
        rpc.submit(before["session_id"], "How is Acme doing?")

    with _engine(fake_openai, clock) as rpc:
        after = _events_since(rpc, before, last_seen=1)

    assert after == {"events": [], "latest_seq": 2, "truncated": True, "epoch": before["epoch"]}


def test_catching_up_on_a_session_the_engine_never_stored_is_not_found(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        _events_since(rpc, {"session_id": "never-created", "epoch": "e"}, last_seen=0)

    assert refused.value.code == 4004


def test_idle_sessions_past_the_cap_are_dropped_least_recently_used_first(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("Globex is stalled.")
    app = create_app(
        openai=fake_openai.client(), clock=clock, event_buffers=EventBuffers(replay_sessions=2)
    )
    with rep_client(app) as client:
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            acme = rpc.call("session.create")
            rpc.submit(acme["session_id"], "How is Acme doing?")
            globex = rpc.call("session.create")
            rpc.submit(globex["session_id"], "And Globex?")
        with client.websocket_connect("/ws") as socket:
            Rpc(socket).call("session.resume", {"session_id": acme["session_id"]})

        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            rpc.call("session.create")
            kept = _events_since(rpc, acme, last_seen=1)
            dropped = _events_since(rpc, globex, last_seen=1)
            resumed = rpc.call("session.resume", {"session_id": globex["session_id"]})

    assert ([event["seq"] for event in kept["events"]], kept["truncated"]) == ([2], False)
    assert dropped == {"events": [], "latest_seq": 2, "truncated": True, "epoch": globex["epoch"]}
    assert (resumed["running"], resumed["latest_seq"]) == (False, 2)


def test_idle_sessions_are_dropped_once_all_buffers_together_pass_their_byte_cap(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # Each session's two events take about 2,300 bytes: one session fits in 4,000, two don't.
    fake_openai.reply("a" * 1_000)
    fake_openai.reply("g" * 1_000)
    buffers = EventBuffers(replay_total_bytes=4_000)
    app = create_app(openai=fake_openai.client(), clock=clock, event_buffers=buffers)
    with rep_client(app) as client:
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            acme = rpc.call("session.create")
            rpc.submit(acme["session_id"], "Spell out Acme")
            globex = rpc.call("session.create")
            rpc.submit(globex["session_id"], "Spell out Globex")

        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            rpc.call("session.create")
            dropped = _events_since(rpc, acme, last_seen=1)
            kept = _events_since(rpc, globex, last_seen=1)

    assert (dropped["events"], dropped["truncated"]) == ([], True)
    assert ([event["seq"] for event in kept["events"]], kept["truncated"]) == ([2], False)


def test_a_session_running_or_watched_by_a_client_is_kept_past_the_cap(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hold = Hold()
    fake_openai.reply("Acme ", hold, "renews in March.")
    fake_openai.reply("Globex is stalled.")
    app = create_app(
        openai=fake_openai.client(), clock=clock, event_buffers=EventBuffers(replay_sessions=1)
    )
    with rep_client(app) as client:
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            acme = rpc.call("session.create")
            rpc.call("prompt.submit", {"session_id": acme["session_id"], "text": "How is Acme?"})
            rpc.event()
            hold.wait_reached()
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            globex = rpc.call("session.create")
            rpc.submit(globex["session_id"], "And Globex?")

            running = _events_since(rpc, acme, last_seen=1)
            hold.release()
            rpc.events_until_complete()
            watched = _events_since(rpc, globex, last_seen=1)

    assert (running["events"], running["truncated"]) == ([], False)
    assert ([event["seq"] for event in watched["events"]], watched["truncated"]) == ([2], False)


@contextmanager
def _engine(
    fake_openai: FakeOpenAI, clock: MovableClock, buffers: EventBuffers | None = None
) -> Generator[Rpc]:
    """One run of the engine on the test's ATLAS_HOME, with one client socket."""
    with (
        rep_client(
            create_app(openai=fake_openai.client(), clock=clock, event_buffers=buffers)
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def _events_since(rpc: Rpc, created: Json, *, last_seen: int) -> Json:
    return rpc.call(
        "session.events.since",
        {"session_id": created["session_id"], "epoch": created["epoch"], "last_seen": last_seen},
    )
