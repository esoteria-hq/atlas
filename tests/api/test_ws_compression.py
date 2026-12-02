"""Compression over /ws: a session past 250K input tokens is summarized in place and carries on."""

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.harness import session_context
from atlas.store.db import connect
from atlas.store.usage import model_calls
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.session_search_cases import search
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

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


# A reply long enough (40,000 tokens at 4 characters a token) that the recent tail kept verbatim
# after compression stops short of it.
LONG_BRIEF = "Acme renews in March. " + "Their champion is Dana Ruiz. " * 5_600
SUMMARY = "Checkpoint: the rep asked about Acme, which renews in March."
PAST_THE_THRESHOLD = Usage(input_tokens=250_000, output_tokens=200)


def _said(item: dict[str, Any]) -> tuple[str, str]:
    """An input item as (who, what): a message's role and text, or a call or its output."""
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
    """A session whose last request carried 250K input tokens: a long brief on Acme, then a run
    that saved a memory about the rep."""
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

    [summary_call] = _summary_calls(fake_openai)
    asked = conversation(summary_call)[0]["content"]
    sent = fake_openai.requests[-1]
    said = [_said(item) for item in conversation(sent) if item["type"] != "reasoning"]
    assert summary_call["reasoning"] == {"effort": "high"}
    assert "[USER]: How is Acme doing?" in asked and "Remember that I cover" not in asked
    assert "Today is Monday, October 12, 2026." in asked
    assert said[0][0] == "user" and SUMMARY in said[0][1]
    assert said[0][1].startswith("[EARLIER CONVERSATION, SUMMARISED]")
    assert [who for who, _ in said] == ["user", "user", "call", "output", "assistant", "user"]
    assert [what.split("\n\n[Now:")[0] for who, what in said[1:] if who != "output"] == [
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
    # The rep's 1.2M-character paste would be 300K tokens at four characters a token, but OpenAI
    # measured the whole request at 60K: the session is nowhere near 250K.
    fake_openai.reply("Acme renews in March.", usage=Usage(input_tokens=60_000))
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing? " + "Dana said yes. " * 80_000)

    events = rpc.submit(session_id, "And Globex?")

    assert _summary_calls(fake_openai) == []
    assert events[-1]["payload"]["text"] == "Globex is stalled."


def test_encrypted_reasoning_counts_nothing_toward_the_models_request_budget(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # 2.4M characters of ciphertext would be 600K tokens, past the 512K budget, at four
    # characters a token; OpenAI prices it by its own count, far smaller.
    fake_openai.reply(Reasoning("x" * 2_400_000), "Acme renews in March.")
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    events = rpc.submit(session_id, "And Globex?")

    assert events[-1]["payload"]["text"] == "Globex is stalled."


def test_what_was_sent_since_counts_even_when_the_last_estimate_was_larger(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # An earlier release priced ciphertext into the estimate it saved with each reply, so the
    # request now estimates smaller than that one; the rep's long paste still counts.
    fake_openai.reply("Acme renews in March.", usage=Usage(input_tokens=60_000))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    with closing(connect()) as database:
        database.execute("UPDATE model_request_estimates SET input_tokens=input_tokens+300000")
        database.commit()
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Read it.")

    rpc.submit(session_id, "Read this transcript: " + "Dana said yes. " * 56_000)

    assert len(_summary_calls(fake_openai)) == 1


def test_the_summarizer_is_told_the_task_atlas_is_on_now_though_its_ask_is_kept_apart(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-10-21: the newest ask sat in the recent tail, so the summarizer saw only an
    # older, answered question and called that the active task.
    ask = "Draft outreach to Globex's founders; don't send anything."
    remember = {"action": "write", "section": "Facts", "fact": "Globex is founder-led."}
    fake_openai.reply(LONG_BRIEF)
    fake_openai.reply(ToolCall("UpdateMemory", remember), usage=PAST_THE_THRESHOLD)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Draft ready.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    rpc.submit(session_id, ask)

    [summary_call] = _summary_calls(fake_openai)
    asked = conversation(summary_call)[0]["content"]
    turns = asked.split("TURNS TO SUMMARIZE:")[1]
    assert "[USER]: How is Acme doing?" in turns and ask not in turns
    assert f"[USER]: {ask}" in asked.split("TURNS TO SUMMARIZE:")[0]
    assert "## Earlier requests" in prompt_sent(summary_call)


def test_after_a_compaction_the_exact_note_is_the_newest_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The summary may blur the record; the Task note written after the compaction is exact, and
    # newer than the note the kept tail carries from an earlier run
    # (docs/adr/2026-10-22-the-conversation-is-written-once.md).
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    sent = fake_openai.requests[-1]["input"]
    # The session context stays first, the summary after it.
    assert sent[0]["content"].startswith(session_context.OPEN)
    assert sent[1]["content"].startswith("[EARLIER CONVERSATION, SUMMARISED]")
    assert sent[-3]["content"].startswith("And Globex?")
    assert '"atlas_context_evidence"' in sent[-2]["content"]
    assert sent[-1]["role"] == "developer" and sent[-1]["content"].startswith("[CURRENT TASK]")
    notes = [item for item in sent[1:] if item.get("role") == "developer"]
    assert len(notes) == 2 and notes[-1] is sent[-1]


def _summary_calls(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.side_requests if is_compression_call(body)]


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def test_the_history_still_shows_the_whole_conversation_and_says_which_messages_are_compacted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = long_session(fake_openai, rpc)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    history = _history(rpc, session_id)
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
    before = _history(rpc, session_id)

    with pytest.raises(RpcError) as refused:
        _replace(rpc, session_id, before[0]["id"], "How is Initech doing?")

    assert refused.value.code == -32602
    assert refused.value.message == (
        f"Message {before[0]['id']} was compacted: Atlas summarized it to keep this long session"
        " going, so it can no longer be edited."
    )
    assert _history(rpc, session_id) == before


def test_an_edit_in_the_recent_tail_keeps_the_summary(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    globex = next(m["id"] for m in _history(rpc, session_id) if m["text"] == "And Globex?")
    fake_openai.reply("Initech signs on Friday.")

    _replace(rpc, session_id, globex, "And Initech?")
    rpc.events_until_complete()

    said = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert said[0][1].startswith("[EARLIER CONVERSATION, SUMMARISED]") and SUMMARY in said[0][1]
    assert [what.split("\n\n[Now:")[0] for who, what in said if who == "user"][1:] == [
        "Remember that I cover the Nordics",
        "And Initech?",
    ]
    assert len(_summary_calls(fake_openai)) == 1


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
    edited = next(m["id"] for m in _history(rpc, session_id) if m["text"].startswith("Remember"))
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    _replace(rpc, session_id, edited, "And Globex?")
    events = rpc.events_until_complete()

    assert _summary_calls(fake_openai) == []
    assert [event["type"] for event in events] == ["message.delta", "message.complete"]
    said = [_said(item)[1].split("\n\n[Now:")[0] for item in conversation(fake_openai.requests[-1])]
    assert said == ["Who is Acme?", "Acme is a logistics firm.", "And Globex?"]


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
    assert [_said(item)[1].split("\n\n[Now:")[0] for item in conversation(refused)] == [
        "How is Acme doing?",
        "Acme renews in March.",
        "And Globex?",
    ]
    said = [_said(item)[1].split("\n\n[Now:")[0] for item in conversation(retried)]
    assert SUMMARY in said[0] and said[1:] == ["And Globex?"]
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


def test_a_tool_call_and_its_result_stay_together_on_one_side_of_the_boundary(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply("Acme is a logistics firm.")
    # A long brief, then a memory call, in one reply: the tail's ceiling falls between them.
    fake_openai.reply(LONG_BRIEF, ToolCall("UpdateMemory", remember))
    fake_openai.reply("Saved.", usage=PAST_THE_THRESHOLD)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    rpc.submit(session_id, "Brief me on Acme and remember the renewal")

    rpc.submit(session_id, "And Globex?")

    # The ceiling falls between the brief and the rest: the call goes with its result.
    said = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert [who for who, _ in said] == ["user", "assistant", "call", "output", "assistant", "user"]
    assert SUMMARY in said[0][1] and said[1][1] == LONG_BRIEF
    assert all("Who is Acme?" not in what and "Brief me" not in what for _, what in said)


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

    second = conversation(_summary_calls(fake_openai)[-1])[0]["content"]
    said = [_said(item)[1] for item in conversation(fake_openai.requests[-1])]
    assert f"PREVIOUS CHECKPOINT:\n{SUMMARY}" in second
    assert "NEW TURNS TO INCORPORATE:" in second
    assert "And Globex?" in second
    assert "Both renew in March." in said[0] and all(SUMMARY not in what for what in said)
    assert [m["compacted"] for m in _history(rpc, session_id)] == [True] * 8 + [False] * 2


def test_a_summary_call_that_fails_leaves_the_session_as_it_was_and_the_run_goes_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = long_session(fake_openai, rpc)
    fake_openai.fail(500, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    events = rpc.submit(session_id, "And Globex?")

    said = [_said(item)[1].split("\n\n[Now:")[0] for item in conversation(fake_openai.requests[-1])]
    assert said[0] == "How is Acme doing?"
    assert [e["payload"]["kind"] for e in events if e["type"] == "status.update"] == ["compacting"]
    assert events[-1]["payload"]["status"] == "complete"
    assert not any(m["compacted"] for m in _history(rpc, session_id))


def test_session_search_finds_this_sessions_compacted_messages_without_its_summary(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _compressed_session(fake_openai, rpc)
    asked = _history(rpc, session_id)[0]["id"]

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
    history = _history(rpc, session_id)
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


def test_what_a_stopped_reply_wrote_counts_toward_the_next_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The stopped call records no usage: the last call that did carried 249,000 tokens, and the
    # rep's next message plus the 2,500 tokens the stopped reply wrote take the next past 250K.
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

    assert len(_summary_calls(fake_openai)) == 1
    assert events[0]["payload"]["kind"] == "compacting"


def test_a_stopped_reply_keeps_its_call_and_the_cancelled_result_together(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply("Acme is a logistics firm.", usage=Usage(input_tokens=240_000))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Who is Acme?")
    hold = Hold()
    # Stopped after a long brief (which takes the next request past 250K) and a finished memory
    # call: the tail's ceiling falls between them.
    fake_openai.reply(LONG_BRIEF, ToolCall("UpdateMemory", remember), hold, "never sent")
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Brief me on Acme"})
    hold.wait_reached()
    rpc.event()
    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Globex is stalled.")

    rpc.submit(session_id, "And Globex?")

    said = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert [who for who, _ in said] == ["user", "assistant", "call", "output", "user"]
    assert SUMMARY in said[0][1] and said[1][1] == LONG_BRIEF
    assert said[3][1].startswith("[Stopped by the user: UpdateMemory did not run.")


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
    summary = conversation(sent)[0]["content"]
    assert "If no message from the rep appears AFTER this summary, do nothing" not in summary
    assert events[-1]["payload"]["text"] == "Renewal risks assessed."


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
    assert len(_history(rpc, session)[0]["text"]) > 2_000_000


def test_summary_sources_and_output_redact_credentials_but_keep_source_identifiers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        "Contract contract-731 dated 2026-09-30. password=private-value\n" + LONG_BRIEF,
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Receipt contract-731; password=private-value", when=is_compression_call)
    fake_openai.reply("The contract is dated September 30.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the contract")
    rpc.submit(session, "What date was it signed?")

    summarizer = str(conversation(_summary_calls(fake_openai)[0]))
    next_request = str(conversation(fake_openai.requests[-1]))
    assert "private-value" not in summarizer
    assert "private-value" not in next_request
    assert "contract-731" in next_request
    assert "2026-09-30" in next_request
    assert "message_id" in next_request


def test_a_temporary_summary_failure_retries_before_the_main_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = long_session(fake_openai, rpc)
    fake_openai.fail(503, when=is_compression_call)
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Recovered without losing the request.")
    events = rpc.submit(session, "And Globex?")
    assert len(_summary_calls(fake_openai)) == 2
    assert SUMMARY in str(conversation(fake_openai.requests[-1]))
    assert events[-1]["payload"]["status"] == "complete"


def test_checkpoint_redacts_bearer_headers_and_recovers_omitted_middle_identifiers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    secret = "Authorization: Bearer abcdefghijklmnopqrstuvwxyz"
    fake_openai.reply(
        "Opening\n"
        + "ordinary history. " * 6000
        + "\nartifact-middle-731 saved/contracts/final.txt 2026-09-30\n"
        + "ordinary history. " * 6000
        + "\n"
        + secret,
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply("Earlier research. " + secret, when=is_compression_call)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "artifact-middle-731"}))
    fake_openai.reply("Recovered the original artifact reference.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research the contract, without sending anything.")
    rpc.submit(session, "Recover its exact artifact reference")
    compressed = str(conversation(fake_openai.requests[-2]))
    assert "abcdefghijklmnopqrstuvwxyz" not in compressed
    assert "artifact-middle-731" in compressed
    assert "artifact-middle-731" in str(conversation(fake_openai.requests[-1]))
    assert any(message["compacted"] for message in _history(rpc, session))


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
    assert not any(message["compacted"] for message in _history(rpc, session))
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
    assert not any(message["compacted"] for message in _history(rpc, session))
    assert len(_summary_calls(fake_openai)) == 1
