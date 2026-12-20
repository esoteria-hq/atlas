"""Recoverable context limits and failed compression over the engine socket."""

from contextlib import closing

import pytest

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_ws_compression import (
    LONG_BRIEF,
    SUMMARY,
    long_session,
    reply_item,
    session_history,
    summary_calls,
)
from tests.fakes.fake_openai import (
    FakeOpenAI,
    conversation,
)
from tests.fakes.side_calls import is_compression_call

pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_a_request_openai_refuses_as_too_large_is_compressed_and_sent_once_more(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    fake_openai.fail(400, "context_length_exceeded")
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    events = rpc.submit(session_id, "And Globex?")

    refused, retried = fake_openai.requests[1:]
    assert [reply_item(item)[1].split("\n\n[Now:")[0] for item in conversation(refused)] == [
        "How is Acme doing?",
        "Acme renews in March.",
        "And Globex?",
    ]
    said = [reply_item(item)[1].split("\n\n[Now:")[0] for item in conversation(retried)]
    assert said[0] == "compact_conversation" and SUMMARY in said[1] and said[2:] == ["And Globex?"]
    assert [e["payload"].get("kind") for e in events if e["type"] == "status.update"] == [
        "compacting",
        "compacted",
    ]
    assert events[-1]["payload"]["status"] == "complete"


def test_a_request_still_too_large_after_compressing_ends_the_run_with_the_error(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    fake_openai.fail(400, "context_length_exceeded")
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.fail(400, "context_length_exceeded")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    events = rpc.submit(session_id, "And Globex?")

    assert len(fake_openai.requests) == 3
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["error"] == (
        "This conversation is too long for Atlas to take in at once. Start a new chat, or ask "
        "about a smaller part of it."
    )


def test_a_summary_call_that_fails_leaves_the_session_as_it_was_and_the_run_goes_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = long_session(fake_openai, rpc)
    fake_openai.fail(500, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    said = [
        reply_item(item)[1].split("\n\n[Now:")[0] for item in conversation(fake_openai.requests[-1])
    ]
    assert said[0] == "How is Acme doing?"
    assert [e["payload"]["kind"] for e in events if e["type"] == "status.update"] == ["compacting"]
    assert events[-1]["payload"]["status"] == "complete"
    assert not any(m["compacted"] for m in session_history(rpc, session_id))


def test_an_indivisible_oversized_instruction_is_a_recoverable_input_problem(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Follow every direction: " + "do this; " * 260_000)
    assert fake_openai.requests == []
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["status"] == "waiting"
    assert task["wait_reason"] == "context"
    assert "too large" in events[-1]["payload"]["error"].lower()
    assert len(session_history(rpc, session)[0]["text"]) > 2_000_000


def test_a_temporary_summary_failure_retries_before_the_main_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = long_session(fake_openai, rpc)
    fake_openai.fail(503, when=is_compression_call)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Recovered without losing the request.")
    events = rpc.submit(session, "And Globex?")
    assert len(summary_calls(fake_openai)) == 2
    assert SUMMARY in str(conversation(fake_openai.requests[-1]))
    assert events[-1]["payload"]["status"] == "complete"


@pytest.mark.parametrize(
    "summary", ["", "Unhelpful expansion. " * 6000], ids=["empty", "oversized"]
)
def test_invalid_summaries_keep_original_history_and_record_rejection(
    fake_openai: FakeOpenAI, rpc: Rpc, summary: str
) -> None:
    session = long_session(fake_openai, rpc)
    fake_openai.reply(summary, when=is_compression_call)
    fake_openai.reply("Original context remains usable.")
    events = rpc.submit(session, "Finish the research")
    assert events[-1]["payload"]["status"] == "complete"
    assert not any(message["compacted"] for message in session_history(rpc, session))
    with closing(connect()) as database:
        rows = database.execute(
            "SELECT outcome,trigger,coverage_count,duration_ms FROM compaction_attempts"
        ).fetchall()
    assert len(rows) == 1 and rows[0][0] == "rejected"
    assert rows[0][1] == "threshold" and rows[0][2] > 0 and rows[0][3] >= 0


def test_failed_forced_compression_leaves_a_recoverable_context_blocker(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(LONG_BRIEF)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    fake_openai.fail(400, "context_length_exceeded")
    fake_openai.fail(401, when=is_compression_call)
    events = rpc.submit(session, "Finish it")
    task = next(
        task
        for task in rpc.call("task.list", {"session_id": session})["tasks"]
        if task["instruction"] == "Finish it"
    )
    assert task["status"] == "waiting" and task["wait_reason"] == "context"
    assert events[-1]["payload"]["status"] == "error"
    assert not any(message["compacted"] for message in session_history(rpc, session))
    assert len(summary_calls(fake_openai)) == 1
