"""Compression over /ws: a session past 250K input tokens is summarized in place and carries on."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.harness import session_context
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Hold,
    Reasoning,
    ToolCall,
    Usage,
    conversation,
    prompt_sent,
    task_note,
)
from tests.fakes.side_calls import is_compression_call

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


LONG_BRIEF = "Acme renews in March. " + "Their champion is Dana Ruiz. " * 5_600
SUMMARY = "Checkpoint: the rep asked about Acme, which renews in March."
PAST_THE_THRESHOLD = Usage(input_tokens=250_000, output_tokens=200)


def reply_item(item: dict[str, Any]) -> tuple[str, str]:
    match item["type"]:
        case "message":
            return item["role"], item["content"]
        case "function_call":
            return "call", item["name"]
        case "function_call_output":
            return "output", item["output"]
        case kind:
            return kind, ""


def long_session(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply(ToolCall("UpdateMemory", remember))
    fake_openai.reply("Saved.", usage=PAST_THE_THRESHOLD)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    rpc.submit(session_id, "Remember that I cover the Nordics")
    return session_id


def test_past_250k_input_tokens_the_next_request_carries_a_summary_and_the_recent_tail(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    session_id = long_session(fake_openai, rpc)
    first = prompt_sent(fake_openai.requests[0])
    clock.now = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    [summary_call] = summary_calls(fake_openai)
    asked = conversation(summary_call)[0]["content"]
    sent = fake_openai.requests[-1]
    said = [reply_item(item) for item in conversation(sent) if item["type"] != "reasoning"]
    assert summary_call["reasoning"] == {"effort": "high"}
    assert "[USER]: How is Acme doing?" in asked and "Remember that I cover" not in asked
    assert "Today is Monday, October 12, 2026." in asked
    assert said[0] == ("call", "compact_conversation")
    assert said[1][0] == "output" and SUMMARY in said[1][1]
    assert said[1][1].startswith("[EARLIER CONVERSATION, SUMMARISED]")
    assert [who for who, _ in said] == [
        "call",
        "output",
        "user",
        "call",
        "output",
        "assistant",
        "user",
    ]
    assert [what.split("\n\n[Now:")[0] for who, what in said[2:] if who != "output"] == [
        "Remember that I cover the Nordics",
        "UpdateMemory",
        "Saved.",
        "And Globex?",
    ]
    assert all("How is Acme doing?" not in what for _, what in said)
    assert "Covers the Nordics." not in first
    assert "Covers the Nordics." in prompt_sent(sent)
    assert "Conversation started: Friday, October 09, 2026" in prompt_sent(sent)
    assert [event["type"] for event in events][:2] == ["status.update", "status.update"]
    assert events[-1]["payload"]["text"] == "Globex is stalled."


def test_what_openai_measured_decides_and_is_never_raised_to_a_character_count(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.", usage=Usage(input_tokens=60_000))
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing? " + "Dana said yes. " * 80_000)

    events = rpc.submit(session_id, "And Globex?")

    assert summary_calls(fake_openai) == []
    assert events[-1]["payload"]["text"] == "Globex is stalled."


def test_encrypted_reasoning_counts_nothing_toward_the_models_request_budget(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # 2.4M characters pass the 512K budget at four a token; OpenAI counts ciphertext far smaller.
    fake_openai.reply(Reasoning("x" * 2_400_000), "Acme renews in March.")
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    events = rpc.submit(session_id, "And Globex?")

    assert events[-1]["payload"]["text"] == "Globex is stalled."


def test_what_was_sent_since_counts_even_when_the_last_estimate_was_larger(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.", usage=Usage(input_tokens=60_000))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    with closing(connect()) as database:
        database.execute("UPDATE model_request_estimates SET input_tokens=input_tokens+300000")
        database.commit()
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Read it.")

    rpc.submit(session_id, "Read this transcript: " + "Dana said yes. " * 56_000)

    assert len(summary_calls(fake_openai)) == 1


def test_the_summarizer_is_told_the_task_atlas_is_on_now_though_its_ask_is_kept_apart(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    ask = "Draft outreach to Globex's founders; don't send anything."
    remember = {"action": "write", "section": "Facts", "fact": "Globex is founder-led."}
    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply(ToolCall("UpdateMemory", remember), usage=PAST_THE_THRESHOLD)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Draft ready.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    rpc.submit(session_id, ask)

    [summary_call] = summary_calls(fake_openai)
    asked = conversation(summary_call)[0]["content"]
    turns = asked.split("TURNS TO SUMMARIZE:")[1]
    assert "[USER]: How is Acme doing?" in turns and ask not in turns
    assert f"[USER]: {ask}" in asked.split("TURNS TO SUMMARIZE:")[0]
    assert "## Earlier requests" in prompt_sent(summary_call)


def test_after_a_compaction_the_exact_note_is_the_newest_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The Task note is exact (docs/adr/2026-10-22-the-conversation-is-written-once.md).
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    sent = fake_openai.requests[-1]["input"]
    assert sent[0]["content"].startswith(session_context.OPEN)
    assert sent[1]["type"] == "function_call" and sent[1]["name"] == "compact_conversation"
    assert sent[2]["type"] == "function_call_output"
    assert sent[2]["output"].startswith("[EARLIER CONVERSATION, SUMMARISED]")
    assert sent[-3]["content"].startswith("And Globex?")
    assert '"atlas_context_evidence"' in sent[-2]["content"]
    assert sent[-1]["role"] == "developer" and sent[-1]["content"].startswith("[CURRENT TASK]")
    notes = [item for item in sent[1:] if item.get("role") == "developer"]
    assert len(notes) == 2 and notes[-1] is sent[-1]


def summary_calls(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_compression_call(body)]


def session_history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def test_a_tool_call_and_its_result_stay_together_on_one_side_of_the_boundary(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply("Acme is a logistics firm.")
    fake_openai.reply(LONG_BRIEF, ToolCall("UpdateMemory", remember))
    fake_openai.reply("Saved.", usage=PAST_THE_THRESHOLD)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    rpc.submit(session_id, "Brief me on Acme and remember the renewal")

    rpc.submit(session_id, "And Globex?")

    said = [reply_item(item) for item in conversation(fake_openai.requests[-1])]
    assert [who for who, _ in said] == [
        "call",
        "output",
        "assistant",
        "call",
        "output",
        "assistant",
        "user",
    ]
    assert said[0] == ("call", "compact_conversation")
    assert SUMMARY in said[1][1] and said[2][1] == LONG_BRIEF
    assert all("Who is Acme?" not in what and "Brief me" not in what for _, what in said)


def test_what_a_stopped_reply_wrote_counts_toward_the_next_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme is a logistics firm.", usage=Usage(input_tokens=249_000))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    hold = Hold()
    fake_openai.reply("Acme renews in March. " * 455, hold, "never sent")
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Brief me on Acme"})
    hold.wait_reached()
    rpc.event()
    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    assert len(summary_calls(fake_openai)) == 1
    assert events[0]["payload"]["kind"] == "compacting"


def test_a_stopped_reply_keeps_its_call_and_the_cancelled_result_together(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply("Acme is a logistics firm.", usage=Usage(input_tokens=240_000))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    hold = Hold()
    fake_openai.reply(LONG_BRIEF, ToolCall("UpdateMemory", remember), hold, "never sent")
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Brief me on Acme"})
    hold.wait_reached()
    rpc.event()
    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    said = [reply_item(item) for item in conversation(fake_openai.requests[-1])]
    assert [who for who, _ in said] == ["call", "output", "assistant", "call", "output", "user"]
    assert said[0] == ("call", "compact_conversation")
    assert SUMMARY in said[1][1] and said[2][1] == LONG_BRIEF
    assert said[4][1].startswith("[Stopped by the user: UpdateMemory did not run.")


def test_compaction_retains_the_current_authorized_objective_without_another_rep_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    objective = "Investigate Acme and report the renewal risks; do not contact Dana."
    fake_openai.reply(
        LONG_BRIEF,
        ToolCall(
            "UpdateMemory", {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
        ),
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Prior research completed.", when=is_compression_call)
    fake_openai.reply("Renewal risks assessed.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, objective)

    sent = fake_openai.requests[-1]
    assert objective in task_note(sent)
    assert objective not in prompt_sent(sent)
    items = conversation(sent)
    assert items[0]["type"] == "function_call" and items[0]["name"] == "compact_conversation"
    summary = items[1]["output"]
    assert "If no message from the rep appears AFTER this summary, do nothing" not in summary
    assert events[-1]["payload"]["text"] == "Renewal risks assessed."
