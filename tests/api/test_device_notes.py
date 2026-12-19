"""Chat reads Apple Notes through the user's Mac: MacReadNotes's search and read ask the Mac on
the device line at the moment they run, and say plainly when no Mac can answer."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

ACME_NOTE = {
    "id": "x-coredata://notes/ICNote/p12",
    "title": "Acme call",
    "folder": "Deals",
    "account": "iCloud",
    "modified": "2026-10-08T17:30:00+05:30",
    "snippet": "Acme wants the pilot to start in November",
    "shared": False,
    "locked": False,
}


def test_notes_search_asks_the_mac_and_gives_the_model_its_notes(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"action": "search", "query": "Acme pilot"})
        ask = mac.next_ask()
        mac.answer(ask, {"notes": [ACME_NOTE], "more": False})
        events = rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == ("notes.search", {"query": "Acme pilot", "limit": 20})
    found = tool_output(fake_openai)
    assert found["mac"] == "Rowan's MacBook Pro"
    assert found["notes"] == [ACME_NOTE]
    assert events[-1]["payload"]["status"] == "complete"


@pytest.mark.parametrize(
    "arguments",
    [{"action": "search"}, {"action": "search", "query": ""}],
)
def test_notes_search_without_query_lists_recent_notes(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, arguments: dict[str, Any]
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", arguments)
        ask = mac.next_ask()
        mac.answer(ask, {"notes": [ACME_NOTE], "more": False})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == ("notes.search", {"query": "", "limit": 20})
    found = tool_output(fake_openai)
    assert found["notes"] == [ACME_NOTE]
    assert found["message"] == "Found 1 recent notes."


def test_notes_read_gives_the_model_a_whole_note_cut_to_a_fixed_size(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    note = {k: v for k, v in ACME_NOTE.items() if k not in ("snippet", "locked")}
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"action": "read", "note_id": ACME_NOTE["id"]})
        ask = mac.next_ask()
        mac.answer(ask, {"note": {**note, "text": "Pilot " * 10_000}})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == ("notes.read", {"id": ACME_NOTE["id"]})
    read = tool_output(fake_openai)
    assert len(read["note"]["text"]) == 32_000
    assert "first 32,000 characters" in read["message"]


def test_a_call_by_an_old_notes_tools_name_does_what_that_tool_did(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "notes_search", {"query": "Acme", "note_id": ACME_NOTE["id"]})
        ask = mac.next_ask()
        mac.answer(ask, {"notes": [ACME_NOTE], "more": False})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == ("notes.search", {"query": "Acme", "limit": 20})
    assert tool_output(fake_openai)["notes"] == [ACME_NOTE]


def test_with_notes_switched_on_for_no_mac_atlas_says_where_to_switch_it_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
    events = rpc.events_until_complete()

    error = tool_output(fake_openai)["error"]
    assert "Apple Notes isn't switched on for any of the user's computers" in error
    assert "Connectors, Add an app, the Apple Notes tile" in error
    step = next(e for e in events if e["type"] == "tool.complete")["payload"]
    assert step["ok"] is False


def test_a_mac_with_notes_switched_on_that_is_asleep_is_named(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes"):
        pass
    start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
    rpc.events_until_complete()

    assert tool_output(fake_openai)["error"] == (
        "Apple Notes is switched on for Rowan's MacBook Pro, which isn't reachable right now: it"
        " may be asleep, or Atlas isn't running on it."
    )


def test_a_mac_that_switched_notes_off_is_neither_asked_nor_named(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes", "imessage") as mac:
        mac.switch("imessage")
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        rpc.events_until_complete()

    assert "isn't switched on for any of the user's computers" in tool_output(fake_openai)["error"]


def test_the_mac_the_rep_used_last_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with (
        mac_on_the_line(client, "apple_notes", device_id="work", name="Work MacBook") as work,
        mac_on_the_line(client, "apple_notes", device_id="home", name="Home iMac") as home,
    ):
        work.socket.send_json({"type": "active"})
        work.switch("apple_notes")
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        work.answer(work.next_ask(), {"notes": [], "more": False})
        rpc.events_until_complete()
        home.switch("apple_notes")

    assert tool_output(fake_openai)["mac"] == "Work MacBook"


def test_the_macs_refusal_reaches_the_model_with_its_code(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.refuse(mac.next_ask(), "locked", "That note is locked with a password.")
        rpc.events_until_complete()

    assert tool_output(fake_openai) == {
        "error": "That note is locked with a password.",
        "code": "locked",
    }


def test_a_mac_that_goes_away_mid_ask_ends_the_ask(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.next_ask()
    rpc.events_until_complete()

    assert tool_output(fake_openai)["error"] == (
        "Rowan's MacBook Pro went away before it answered: it may have gone to sleep."
    )


def test_stop_ends_the_wait_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        session_id = start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        ask = mac.next_ask()
        stop = rpc.send("session.interrupt", {"session_id": session_id})
        frames = [rpc.frame()]
        while frames[-1].get("params", {}).get("type") != "message.complete":
            frames.append(rpc.frame())
        cancelled = mac.next_cancel()

    assert cancelled == ask["id"]
    assert next(f for f in frames if f.get("id") == stop)["result"] == {"status": "interrupted"}
    events = [f["params"] for f in frames if f.get("method") == "event"]
    step = next(e for e in events if e["type"] == "tool.complete")["payload"]
    assert step["summary"] == "Stopped waiting on Rowan's MacBook Pro."
    assert events[-1]["payload"]["status"] == "interrupted"


def test_a_frame_that_isnt_the_lines_closes_it(client: TestClient) -> None:
    with client.websocket_connect("/device") as socket:
        socket.send_json({"type": "ask", "id": "1", "method": "notes.search", "params": {}})
        closed = socket.receive()

    assert closed == {"type": "websocket.close", "code": 1003, "reason": ""}


def test_an_answer_that_doesnt_fit_its_ask_fails_that_ask_and_the_line_stays_open(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.answer(mac.next_ask(), {"notes": "not a list", "more": False})
        rpc.events_until_complete()
        first = tool_output(fake_openai)
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.answer(mac.next_ask(), {"notes": [ACME_NOTE], "more": False})
        rpc.events_until_complete()

    assert first == {"error": "The Mac's answer didn't make sense.", "code": "failed"}
    assert tool_output(fake_openai)["notes"] == [ACME_NOTE]


def test_a_mac_that_redials_doesnt_jump_ahead_of_the_one_the_rep_used_last(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes", device_id="home", name="Home iMac"):
        pass
    with (
        mac_on_the_line(client, "apple_notes", device_id="work", name="Work MacBook") as work,
        mac_on_the_line(client, "apple_notes", device_id="home", name="Home iMac") as home,
    ):
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        work.answer(work.next_ask(), {"notes": [], "more": False})
        rpc.events_until_complete()
        home.switch("apple_notes")

    assert tool_output(fake_openai)["mac"] == "Work MacBook"


def test_when_the_mac_used_last_goes_away_the_next_awake_one_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes", device_id="home", name="Home iMac") as home:
        with mac_on_the_line(client, "apple_notes", device_id="work", name="Work MacBook") as work:
            start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
            work.next_ask()
        home.answer(home.next_ask(), {"notes": [ACME_NOTE], "more": False})
        rpc.events_until_complete()

    found = tool_output(fake_openai)
    assert (found["mac"], found["notes"]) == ("Home iMac", [ACME_NOTE])
