"""The desktop's timings over /ws (`desktop.beats`): a Compose press's key, capsule, send, answer
and typing, and an error the desktop logged with the chat open then, each with when it happened
and its session, join the Trace of the run they belong to."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from atlas.store import desktop_beats, runs
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI
from tests.trace_command_cases import atlas

# The tests' clock (tests/api/conftest.py), which a run starts and ends on.
NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()


def test_a_runs_beats_from_the_desktop_join_its_trace(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")
    pressed = {"kind": "compose.pressed", "at": NOW - 1.5, "session_id": session_id, "detail": ""}

    kept = rpc.call(
        "desktop.beats",
        {
            "beats": [
                pressed,
                {"kind": "compose.sent", "at": NOW - 0.2, "session_id": session_id, "detail": ""},
                {
                    "kind": "compose.typed",
                    "at": NOW + 1,
                    "session_id": session_id,
                    "detail": "Mail",
                },
                {"kind": "desktop.error", "at": NOW, "session_id": None, "detail": "No helper"},
            ]
        },
    )

    assert kept == {"kept": 4}
    with closing(connect()) as database:
        [run] = runs.recent(database)
        joined = desktop_beats.of_run(database, run)
    assert [(beat.kind, beat.detail) for beat in joined] == [
        ("compose.pressed", ""),
        ("compose.sent", ""),
        ("compose.typed", "Mail"),
    ]


def test_a_beat_of_a_kind_the_engine_does_not_know_is_refused(rpc: Rpc) -> None:
    try:
        rpc.call(
            "desktop.beats",
            {"beats": [{"kind": "compose.danced", "at": NOW, "session_id": None, "detail": ""}]},
        )
    except RpcError as refused:
        assert refused.code == -32602
    else:
        raise AssertionError("an unknown beat was kept")


def test_a_window_error_shows_in_full_under_the_run_of_the_chat_it_happened_in(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")
    # A stack the desktop logged, far past other beats' 300 characters, its last line kept.
    stack = "TypeError: cannot read 'rows'\n" + "    at render (Chat.tsx:12)\n" * 130 + "END"
    assert 3_000 < len(stack) <= 4_000

    rpc.call(
        "desktop.beats",
        {
            "beats": [
                {"kind": "desktop.error", "at": NOW, "session_id": session_id, "detail": stack},
                {"kind": "desktop.error", "at": NOW, "session_id": None, "detail": "No helper"},
            ]
        },
    )

    with closing(connect()) as database:
        [run] = runs.recent(database)
    shown = atlas(isolated_home, "trace", "show", run.id)
    assert "desktop.error: TypeError: cannot read 'rows'" in shown
    assert "END" in shown
    assert "No helper" not in shown


def test_only_a_desktop_error_keeps_more_than_300_characters(rpc: Rpc) -> None:
    for kind, detail in (("compose.typed", "x" * 301), ("desktop.error", "x" * 4_001)):
        try:
            rpc.call(
                "desktop.beats",
                {"beats": [{"kind": kind, "at": NOW, "session_id": None, "detail": detail}]},
            )
        except RpcError as refused:
            assert refused.code == -32602
        else:
            raise AssertionError(f"a {kind} beat of {len(detail)} characters was kept")


def test_every_desktop_error_shows_in_the_timeline_whatever_its_session(
    rpc: Rpc, isolated_home: Path
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    at = datetime.now(UTC).timestamp() - 60

    rpc.call(
        "desktop.beats",
        {
            "beats": [
                {"kind": "desktop.error", "at": at, "session_id": session_id, "detail": "In chat"},
                {"kind": "desktop.error", "at": at + 1, "session_id": None, "detail": "No chat"},
            ]
        },
    )

    an_hour_before = datetime.fromtimestamp(at - 3600, UTC).strftime("%Y-%m-%dT%H:%M")
    shown = atlas(isolated_home, "trace", "timeline", "--since", an_hour_before)
    assert "desktop desktop.error: In chat" in shown
    assert "desktop desktop.error: No chat" in shown
