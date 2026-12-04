"""History, editing and search around a compacted chat session."""

import json
from contextlib import closing

import pytest

from atlas.store.db import connect
from atlas.store.usage import model_calls
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.session_search_cases import search
from tests.api.test_ws_compression import (
    LONG_BRIEF,
    PAST_THE_THRESHOLD,
    SUMMARY,
    long_session,
    reply_item,
    session_history,
    summary_calls,
)
from tests.fakes.fake_openai import (
    FakeOpenAI,
    ToolCall,
    conversation,
    prompt_sent,
)
from tests.fakes.side_calls import is_compression_call

pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_the_history_still_shows_the_whole_conversation_and_says_which_messages_are_compacted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    history = session_history(rpc, session_id)
    assert [(m["role"], m["text"], m["compacted"]) for m in history] == [
        ("rep", "How is Acme doing?", True),
        ("atlas", LONG_BRIEF, True),
        ("rep", "Remember that I cover the Nordics", False),
        ("atlas", "Saved.", False),
        ("rep", "And Globex?", False),
        ("atlas", "Globex is stalled.", False),
    ]
    status = [event["payload"] for event in events if event["type"] == "status.update"]
    assert [(payload["kind"], payload["compacted_through"]) for payload in status] == [
        ("compacting", None),
        ("compacted", history[1]["id"]),
    ]
    assert events[0]["type"] == "status.update" and events[-1]["type"] == "message.complete"


def _compressed_session(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """`long_session` after one more run, which compressed it."""
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    rpc.submit(session_id, "And Globex?")
    return session_id


def _replace(rpc: Rpc, session_id: str, message_id: int, text: str) -> Json:
    params = {
        "session_id": session_id,
        "text": text,
        "truncate_before_message_id": message_id,
        "confirm_truncate": True,
    }
    return rpc.call("prompt.submit", params)


def test_an_edit_of_a_compacted_message_is_refused_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    before = session_history(rpc, session_id)

    with pytest.raises(RpcError) as refused:
        _replace(rpc, session_id, before[0]["id"], "How is Initech doing?")

    assert refused.value.code == -32602
    assert refused.value.message == (
        f"Message {before[0]['id']} was compacted: Atlas summarized it to keep this long session"
        " going, so it can no longer be edited."
    )
    assert session_history(rpc, session_id) == before


def test_an_edit_in_the_recent_tail_keeps_the_summary(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    globex = next(m["id"] for m in session_history(rpc, session_id) if m["text"] == "And Globex?")
    fake_openai.reply("Initech signs on Friday.")

    _replace(rpc, session_id, globex, "And Initech?")
    rpc.events_until_complete()

    said = [reply_item(item) for item in conversation(fake_openai.requests[-1])]
    assert said[0][1].startswith("[EARLIER CONVERSATION, SUMMARISED]") and SUMMARY in said[0][1]
    assert [what.split("\n\n[Now:")[0] for who, what in said if who == "user"][1:] == [
        "Remember that I cover the Nordics",
        "And Initech?",
    ]
    assert len(summary_calls(fake_openai)) == 1


def test_an_edit_that_replaces_the_reply_past_250k_tokens_compresses_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The last call carried 250K tokens, but the edit takes its reply out of the conversation:
    # what is left is small.
    fake_openai.reply("Acme is a logistics firm.")
    fake_openai.reply("Saved.", usage=PAST_THE_THRESHOLD)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    rpc.submit(session_id, "Remember that I cover the Nordics")
    edited = next(
        m["id"] for m in session_history(rpc, session_id) if m["text"].startswith("Remember")
    )
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    _replace(rpc, session_id, edited, "And Globex?")
    events = rpc.events_until_complete()

    assert summary_calls(fake_openai) == []
    assert [event["type"] for event in events] == ["message.delta", "message.complete"]
    said = [
        reply_item(item)[1].split("\n\n[Now:")[0] for item in conversation(fake_openai.requests[-1])
    ]
    assert said == ["Who is Acme?", "Acme is a logistics firm.", "And Globex?"]


def test_later_runs_resend_the_rebuilt_prompt_and_its_usage_is_recorded(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    fake_openai.reply("Initech signs on Friday.")

    rpc.submit(session_id, "And Initech?")

    compressed, later = fake_openai.requests[-2:]
    assert (
        prompt_sent(later).split("[CURRENT TASK]")[0]
        == prompt_sent(compressed).split("[CURRENT TASK]")[0]
    )
    assert "Covers the Nordics." in prompt_sent(later)
    with closing(connect()) as db:
        tasks = [call.task for call in model_calls(db, session_id)]
    assert tasks.count("compression_summary") == 1
    assert tasks[-3:] == ["compression_summary", "run", "run"]


def test_compacted_messages_are_still_found_by_search_and_the_summary_is_not(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)

    found = rpc.call("session.search", {"query": "Acme doing"})["sessions"]
    summary_only = rpc.call("session.search", {"query": "checkpoint"})["sessions"]

    assert [hit["id"] for hit in found] == [session_id]
    assert summary_only == []


def test_a_second_compression_folds_the_first_summary_into_the_new_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    fake_openai.reply(LONG_BRIEF.replace("Acme", "Initech"), usage=PAST_THE_THRESHOLD)
    rpc.submit(session_id, "How is Initech doing?")
    fake_openai.reply("Both renew in March.", when=is_compression_call)
    fake_openai.reply("Umbrella is new.")

    rpc.submit(session_id, "And Umbrella?")

    second = conversation(summary_calls(fake_openai)[-1])[0]["content"]
    said = [reply_item(item)[1] for item in conversation(fake_openai.requests[-1])]
    assert f"PREVIOUS CHECKPOINT:\n{SUMMARY}" in second
    assert "NEW TURNS TO INCORPORATE:" in second
    assert "And Globex?" in second
    assert "Both renew in March." in said[0] and all(SUMMARY not in what for what in said)
    assert [m["compacted"] for m in session_history(rpc, session_id)] == [True] * 8 + [False] * 2


def test_session_search_finds_this_sessions_compacted_messages_without_its_summary(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    asked = session_history(rpc, session_id)[0]["id"]

    found = search(fake_openai, rpc, {"query": "Acme doing"}, session_id=session_id)
    recent = search(fake_openai, rpc, {"query": "Globex"}, session_id=session_id)

    [hit] = found["results"]
    assert (hit["session_id"], hit["match_message_id"]) == (session_id, asked)
    assert [m["content"] for m in hit["bookend_end"]][-1] == "Remind me what we said"
    assert SUMMARY not in json.dumps(found)
    # The tail is still in Atlas's context, so it isn't found.
    assert recent["results"] == []


def test_session_search_scrolls_around_a_compacted_message_of_this_session(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    history = session_history(rpc, session_id)
    compacted, tail = history[0]["id"], history[2]["id"]

    def scroll(around: int) -> Json:
        arguments = {"session_id": session_id, "around_message_id": around, "window": 1}
        from atlas.store.sessions import display_history

        fake_openai.reply(ToolCall("SearchPastChats", arguments))
        fake_openai.reply("Here is what I found.")
        rpc.submit(session_id, "Recall the original source")
        with closing(connect()) as database:
            outputs = [
                message
                for message in display_history(database, session_id)
                if message.role == "tool"
            ]
            return json.loads(outputs[-1].content)

    around_compacted = scroll(compacted)
    around_tail = scroll(tail)

    assert [m["content"] for m in around_compacted["messages"]] == [
        "How is Acme doing?",
        LONG_BRIEF,
    ]
    assert around_tail["success"] is False
