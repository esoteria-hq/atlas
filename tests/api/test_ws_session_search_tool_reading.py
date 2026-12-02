"""Atlas reads one earlier session with `ReadTranscript`: by its id, tool calls and results
included; a long one as its first twenty and last ten messages, each capped; one that doesn't exist
is an error; with a message id it scrolls around that message, one to twenty messages either side,
or says why it can't; and a search in the old shape with a session id still reads that session."""

import json

from atlas import config
from tests.api.rpc import Rpc
from tests.api.session_search_cases import Json, message_ids, past_session, read, search
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_a_session_id_reads_the_session_tool_calls_and_results_included(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply(ToolCall("UpdateMemory", remember))
    session_id = past_session(fake_openai, rpc, ("Remember that Acme renews in March", "Saved."))
    config.save_rep_timezone("America/New_York")

    result = read(fake_openai, rpc, {"session_id": session_id})

    at = "2026-10-09 11:00 EDT"
    asked, called, _, answered = (m["id"] for m in result["messages"])
    saved = result["messages"][2]
    assert result == {
        "success": True,
        "mode": "read",
        "session_id": session_id,
        "session_meta": {
            "when": at,
            "source": "chat",
            "title": None,
        },
        "message_count": 4,
        "truncated": False,
        "messages": [
            {
                "id": asked,
                "role": "user",
                "content": "Remember that Acme renews in March",
                "timestamp": at,
            },
            {
                "id": called,
                "role": "assistant",
                "content": "",
                "timestamp": at,
                "tool_calls": [{"name": "UpdateMemory", "arguments": json.dumps(remember)}],
            },
            saved,
            {"id": answered, "role": "assistant", "content": "Saved.", "timestamp": at},
        ],
    }
    assert saved["role"] == "tool" and saved["tool_name"] == "UpdateMemory"
    assert json.loads(saved["content"])["message"] == "Entry added."


def test_a_long_session_reads_as_its_first_twenty_and_last_ten_messages_each_capped(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    exchanges = [(f"Point {n}", f"Noted {n}.") for n in range(1, 17)]
    exchanges[0] = ("Point 1", "x" * 3000)
    session_id = past_session(fake_openai, rpc, *exchanges)

    result = read(fake_openai, rpc, {"session_id": session_id})

    contents = [m["content"] for m in result["messages"]]
    assert contents[:4] == ["Point 1", "x" * 2000 + "…", "Point 2", "Noted 2."]
    assert contents[18:] == [
        "Point 10",
        "Noted 10.",
        "Point 12",
        "Noted 12.",
        "Point 13",
        "Noted 13.",
        "Point 14",
        "Noted 14.",
        "Point 15",
        "Noted 15.",
        "Point 16",
        "Noted 16.",
    ]
    assert (result["message_count"], result["truncated"]) == (32, True)
    assert result["message"] == (
        "Session has 32 messages; showing first 20 + last 10. Pass around_message_id (any id "
        "above) to scroll the middle."
    )
    assert result["messages"][1]["original_content_chars"] == 3000


def test_reading_a_session_that_does_not_exist_is_an_error(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result = read(fake_openai, rpc, {"session_id": "nope"})

    assert result == {"error": "session_id not found: nope", "success": False}


def test_a_session_id_with_a_message_id_scrolls_around_that_message_with_whole_messages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    long_note = "Long notes: " + "pilot " * 1000
    exchanges = [(f"Point {n}", f"Noted {n}.") for n in range(1, 13)]
    exchanges[7] = ("Point 8", long_note)
    session_id = past_session(fake_openai, rpc, *exchanges)
    ids = message_ids(rpc, session_id)

    result = read(fake_openai, rpc, {"session_id": session_id, "around_message_id": ids[12]})

    assert [m["id"] for m in result["messages"]] == ids[7:18]
    assert [m["content"] for m in result["messages"][4:9]] == [
        "Noted 6.",
        "Point 7",
        "Noted 7.",
        "Point 8",
        long_note,
    ]
    assert [m["id"] for m in result["messages"] if m.get("anchor")] == [ids[12]]
    assert {key: value for key, value in result.items() if key != "messages"} == {
        "success": True,
        "mode": "scroll",
        "session_id": session_id,
        "around_message_id": ids[12],
        "session_meta": {"when": "2026-10-09 15:00 UTC", "source": "chat", "title": None},
        "window": 5,
        "messages_before": 5,
        "messages_after": 5,
        "hint": (
            "Scroll forward: re-call with around_message_id = the LAST message's id; backward: "
            "the FIRST message's id (the boundary message repeats as an orientation marker). "
            "messages_before/messages_after < window means you've hit that end of the session."
        ),
    }


def test_the_scroll_window_is_between_one_and_twenty_messages_either_side(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = past_session(fake_openai, rpc, *[(f"Point {n}", "Noted.") for n in range(13)])
    ids = message_ids(rpc, session_id)
    asking: str = rpc.call("session.create")["session_id"]

    def scrolled(around: int, window: object) -> tuple[int, int, int]:
        arguments = {"session_id": session_id, "around_message_id": around, "window": window}
        result = read(fake_openai, rpc, arguments, session_id=asking)
        return len(result["messages"]), result["messages_before"], result["messages_after"]

    assert scrolled(ids[12], 0) == (3, 1, 1)
    assert scrolled(ids[12], 2) == (5, 2, 2)
    assert scrolled(ids[12], 50) == (26, 12, 13)
    assert scrolled(ids[0], "wide") == (6, 0, 5)
    assert scrolled(ids[25], 20) == (21, 20, 0)


def test_a_scroll_that_cannot_be_done_says_why(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = past_session(fake_openai, rpc, ("Point 1", "Noted."))
    other = past_session(fake_openai, rpc, ("Point 2", "Noted."))
    current = past_session(fake_openai, rpc, ("Point 3", "Noted."))
    [elsewhere, _] = message_ids(rpc, other)
    [here, _] = message_ids(rpc, current)

    def scroll(session: str, around: object) -> Json:
        arguments = {"session_id": session, "around_message_id": around}
        return search(fake_openai, rpc, arguments, session_id=current)

    assert scroll(session_id, "the middle") == {
        "error": "scroll requires integer around_message_id",
        "success": False,
    }
    assert scroll(session_id, elsewhere) == {
        "error": f"around_message_id {elsewhere} not in session_id {session_id}",
        "success": False,
    }
    assert scroll("nope", elsewhere) == {"error": "session_id not found: nope", "success": False}
    assert scroll(current, here) == {
        "error": (
            "scroll rejected: anchor lives in the current session (already in your active context)"
        ),
        "success": False,
    }


def test_a_search_in_the_old_shape_with_a_session_id_still_reads_that_session(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = past_session(fake_openai, rpc, ("Point 1", "Noted."))

    result = search(fake_openai, rpc, {"session_id": session_id})

    assert (result["mode"], result["session_id"]) == ("read", session_id)
    assert [m["content"] for m in result["messages"]] == ["Point 1", "Noted."]


def test_reading_takes_a_session_id(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result = read(fake_openai, rpc, {})

    assert result == {"error": "Give the session_id of the session to read, from SearchPastChats."}
