"""Corrections: a message the user sends while a run is going cuts an in-flight model call short
at once (`redirected`), skips unstarted tool batches (`steered`), and is taken into the same run
(docs/adr/2026-12-09-a-chat-message-redirects-an-in-flight-model-call.md)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.harness import control
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.slow_steps import slow_step
from tests.api.test_ws_chat import FAKE_USAGE
from tests.api.test_ws_compression import SUMMARY, long_session
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, task_note
from tests.fakes.side_calls import is_compression_call
from tests.store.run_traces import marks_of_the_run

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


UNKNOWN_ZONE = "(UTC; the user's timezone is unknown)"
NOW = f"[Now: Friday, October 09, 2026, 15:00 {UNKNOWN_ZONE}]"
REMEMBER = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def _said(item: Json) -> tuple[str, str]:
    match item:
        case {"type": "message", "role": str() as role, "content": str() as content}:
            return role, content
        case {"type": "function_call", "name": str() as name}:
            return "call", name
        case {"type": "function_call_output", "output": str() as output}:
            return "output", output
        case _:
            return item["type"], ""


def test_a_correction_mid_reply_redirects_the_call_at_once_and_the_same_run_answers_it(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    fake_openai.reply("Globex first: it stalled in legal.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How are my deals?"})
    hold.wait_reached()
    assert rpc.event()["type"] == "message.delta"

    answer = rpc.call("prompt.submit", {"session_id": session_id, "text": "Actually, Globex first"})
    events = rpc.events_until_complete()
    hold.release()

    correction = answer["message_id"]
    assert answer == {"status": "redirected", "message_id": correction}
    assert [(event["type"], event["payload"]) for event in events] == [
        ("message.correction", {"message_id": correction, "text": "Actually, Globex first"}),
        ("message.delta", {"text": "Globex first: it stalled in legal."}),
        (
            "message.complete",
            {
                "status": "complete",
                "text": "Globex first: it stalled in legal.",
                "error": None,
                "reason": None,
                "held": False,
                "usage": FAKE_USAGE,
                "acted": False,
                "checked_in": False,
                "to_type": None,
                "before_steps": False,
                "call_ids": [],
            },
        ),
    ]
    assert [_said(item) for item in conversation(fake_openai.requests[-1])] == [
        ("user", f"How are my deals?\n\n{NOW}"),
        ("assistant", "Acme renews "),
        ("user", f"Actually, Globex first\n\n{NOW}"),
    ]
    asked, reply = _history(rpc, session_id)
    assert asked["text"] == "How are my deals?"
    assert reply["parts"] == [
        {"kind": "text", "text": "Acme renews "},
        {
            "kind": "correction",
            "message_id": correction,
            "text": "Actually, Globex first",
            "files": [],
            "reaction": None,
        },
        {"kind": "text", "text": "Globex first: it stalled in legal."},
    ]
    assert (reply["text"], reply["interrupted"]) == ("Globex first: it stalled in legal.", False)
    assert marks_of_the_run() == {"corrected": 1}


def test_a_reply_that_fails_after_a_correction_is_not_shown_as_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    fake_openai.fail(500)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How are my deals?"})
    hold.wait_reached()
    rpc.event()

    correct_while_held(rpc, session_id, "Globex first", hold, handed)
    events = rpc.events_until_complete()

    assert events[-1]["payload"]["status"] == "yielded"
    reply = _history(rpc, session_id)[-1]
    assert [part["kind"] for part in reply["parts"]] == ["text", "correction"]
    assert reply["interrupted"] is False


def test_a_correction_after_a_tool_ran_follows_its_result_as_a_plain_user_message(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="call-1"))
    fake_openai.reply(hold, "Saved it.")
    fake_openai.reply("Saved. Globex next.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Remember I cover the Nordics"})
    hold.wait_reached()
    before = [rpc.event()["type"] for _ in range(2)]

    answer = correct_while_held(rpc, session_id, "Then look at Globex", hold, handed)
    events = rpc.events_until_complete()

    assert before == ["tool.start", "tool.complete"]
    assert answer["status"] == "redirected"
    assert [event["type"] for event in events] == [
        "message.correction",
        "message.delta",
        "message.complete",
    ]
    sent = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert sent[1:] == [
        ("call", "UpdateMemory"),
        ("output", sent[2][1]),
        ("user", f"Then look at Globex\n\n{NOW}"),
    ]
    assert '"success": true' in sent[2][1]
    reply = _history(rpc, session_id)[-1]
    assert [(part["kind"], part.get("text")) for part in reply["parts"]] == [
        ("tool", None),
        ("correction", "Then look at Globex"),
        ("text", "Saved. Globex next."),
    ]


def test_a_correction_during_a_tool_batch_skips_unstarted_batches(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    step, reviewing = slow_step(fake_openai)
    fake_openai.reply(step, ToolCall("UpdateMemory", REMEMBER, call_id="call-skipped"))
    fake_openai.reply("Switched to Globex.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Check Acme"})
    reviewing.wait_reached()

    asked = rpc.send("prompt.submit", {"session_id": session_id, "text": "Actually, Globex"})
    reviewing.release()
    answer = rpc.answer(asked)
    events = rpc.events_until_complete()

    assert answer["status"] == "steered"
    completed = {
        e["payload"]["tool_call_id"]: e["payload"] for e in events if e["type"] == "tool.complete"
    }
    assert completed["call-skipped"]["ok"] is False
    assert completed["call-skipped"]["summary"] == "Not run: you sent a correction."
    assert events[-1]["payload"]["text"] == "Switched to Globex."


def test_a_correction_cuts_short_a_model_call_stuck_without_a_word_then_the_run_answers_it(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(control, "STUCK_SECONDS", 0.3)
    stuck = Hold()
    fake_openai.reply("Acme renews ", stuck, "in March.")
    fake_openai.reply("Globex first: it stalled in legal.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How are my deals?"})
    stuck.wait_reached()
    assert rpc.event()["payload"] == {"text": "Acme renews "}

    answer = rpc.call("prompt.submit", {"session_id": session_id, "text": "Globex first"})
    events = rpc.events_until_complete()
    stuck.release()

    assert answer == {"status": "redirected", "message_id": answer["message_id"]}
    assert [event["type"] for event in events] == [
        "message.correction",
        "message.delta",
        "message.complete",
    ]
    assert events[-1]["payload"]["status"] == "complete"
    assert [_said(item) for item in conversation(fake_openai.requests[-1])] == [
        ("user", f"How are my deals?\n\n{NOW}"),
        ("assistant", "Acme renews "),
        ("user", f"Globex first\n\n{NOW}"),
    ]
    reply = _history(rpc, session_id)[-1]
    assert [(part["kind"], part.get("text")) for part in reply["parts"]] == [
        ("text", "Acme renews "),
        ("correction", "Globex first"),
        ("text", "Globex first: it stalled in legal."),
    ]
    assert marks_of_the_run() == {"corrected": 1}


def _compressing(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Hold]:
    session_id = long_session(fake_openai, rpc)
    summarizing = Hold()
    fake_openai.reply(summarizing, SUMMARY, when=is_compression_call)
    rpc.call("prompt.submit", {"session_id": session_id, "text": "And Globex?"})
    summarizing.wait_reached()
    assert rpc.event()["payload"]["kind"] == "compacting"
    return session_id, summarizing


def test_a_correction_during_a_compression_waits_for_it_then_goes_to_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, summarizing = _compressing(fake_openai, rpc)
    fake_openai.reply("Globex is stalled; Initech closes Friday.")

    sent = rpc.send("prompt.submit", {"session_id": session_id, "text": "And Initech too"})
    assert rpc.call("ping") == {}
    summarizing.release()
    answer = rpc.answer(sent)
    events = rpc.events_until_complete()

    assert not any(message["compacted"] for message in _history(rpc, session_id))
    assert answer == {"status": "steered", "message_id": answer["message_id"]}
    assert [(event["type"], event["payload"].get("text")) for event in events] == [
        ("message.correction", "And Initech too"),
        ("message.delta", "Globex is stalled; Initech closes Friday."),
        ("message.complete", "Globex is stalled; Initech closes Friday."),
    ]
    said = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert said[-2:] == [
        ("user", f"And Globex?\n\n{NOW}"),
        ("user", f"And Initech too\n\n{NOW}"),
    ]
    assert SUMMARY not in said[0][1]
    assert "And Initech too" in task_note(fake_openai.requests[-1])
    reply = _history(rpc, session_id)[-1]
    assert reply["parts"] == [
        {
            "kind": "correction",
            "message_id": answer["message_id"],
            "text": "And Initech too",
            "files": [],
            "reaction": None,
        },
        {"kind": "text", "text": "Globex is stalled; Initech closes Friday."},
    ]


def test_corrections_waiting_together_reach_the_model_in_the_order_the_rep_sent_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, summarizing = _compressing(fake_openai, rpc)
    fake_openai.reply("Initech, then Hooli.")

    first = rpc.send("prompt.submit", {"session_id": session_id, "text": "And Initech"})
    second = rpc.send("prompt.submit", {"session_id": session_id, "text": "Then Hooli"})
    summarizing.release()
    answers = [rpc.answer(first), rpc.answer(second)]
    events = rpc.events_until_complete()

    assert [answer["status"] for answer in answers] == ["steered", "steered"]
    assert answers[1]["message_id"] > answers[0]["message_id"]
    assert [(event["type"], event["payload"].get("text")) for event in events[:2]] == [
        ("message.correction", "And Initech"),
        ("message.correction", "Then Hooli"),
    ]
    assert [event["type"] for event in events].count("message.complete") == 1
    said = [_said(item) for item in conversation(fake_openai.requests[-1])]
    assert [what.split("\n\n[Now:")[0] for _, what in said[-3:]] == [
        "And Globex?",
        "And Initech",
        "Then Hooli",
    ]
    reply = _history(rpc, session_id)[-1]
    assert [part.get("text") for part in reply["parts"]] == [
        "And Initech",
        "Then Hooli",
        "Initech, then Hooli.",
    ]


def test_a_stop_drops_a_correction_the_run_has_not_taken_yet(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, summarizing = _compressing(fake_openai, rpc)
    sent_before = len(fake_openai.requests)

    waiting = rpc.send("prompt.submit", {"session_id": session_id, "text": "And Initech"})
    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    with pytest.raises(RpcError) as refused:
        rpc.answer(waiting)
    summarizing.release()
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert (refused.value.code, refused.value.message) == (
        4009,
        "You stopped Atlas before it read this message.",
    )
    assert [event["type"] for event in events] == ["message.complete"]
    assert not any(message["compacted"] for message in _history(rpc, session_id))
    assert events[-1]["payload"]["status"] == "interrupted"
    assert len(fake_openai.requests) == sent_before
    history = _history(rpc, session_id)
    assert all(part["kind"] != "correction" for message in history for part in message["parts"])
    assert "And Initech" not in [message["text"] for message in history]


def test_a_correction_during_a_checkpoint_is_applied_before_automatic_resume(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path, handed: Handed
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    hold = Hold()
    fake_openai.reply("Private checkpoint ", hold, "never sent")
    fake_openai.reply("Continue with Globex.")
    fake_openai.reply("Globex: nothing found yet.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Find everything on Acme"})
    hold.wait_reached()
    answer = correct_while_held(
        rpc, session_id, "Stop that, just tell me about Globex", hold, handed
    )
    yielded = rpc.events_until_complete()
    events = rpc.events_until_complete()
    assert answer["status"] == "steered"
    assert yielded[-1]["payload"]["status"] == "yielded"
    assert yielded[-1]["payload"]["text"] == ""
    assert all("Private checkpoint" not in str(event) for event in [*yielded, *events])
    assert events[-1]["payload"]["text"] == "Globex: nothing found yet."
    assert fake_openai.requests[-2]["tool_choice"] == "none"
    assert "Stop that, just tell me about Globex" in task_note(fake_openai.requests[-1])
    assert "Private checkpoint" not in str(_history(rpc, session_id))


def test_another_computer_sees_the_correction_live_in_its_snapshot_and_in_replay(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc, handed: Handed
) -> None:
    cut, answering = Hold(), Hold()
    fake_openai.reply("Acme renews ", cut, "in March.")
    fake_openai.reply("Globex ", answering, "stalled.")
    session_id = rpc.call("session.create")["session_id"]
    created = rpc.call("prompt.submit", {"session_id": session_id, "text": "How are my deals?"})
    cut.wait_reached()
    assert rpc.event()["type"] == "message.delta"
    with client.websocket_connect("/ws") as socket:
        other = Rpc(socket)
        resumed = other.call("session.resume", {"session_id": session_id})

        correction = correct_while_held(rpc, session_id, "Globex first", cut, handed)["message_id"]
        answering.wait_reached()
        seen = [other.event() for _ in range(2)]
        with client.websocket_connect("/ws") as late_socket:
            late = Rpc(late_socket)
            snapshot = late.call("session.resume", {"session_id": session_id})["inflight"]
            params = {"session_id": session_id, "epoch": resumed["epoch"], "last_seen": 0}
            replayed = late.call("session.events.since", params)["events"]
        answering.release()
        other.events_until_complete()

    shown = {"message_id": correction, "text": "Globex first"}
    assert created["status"] == "streaming"
    assert [(event["type"], event["payload"]) for event in seen] == [
        ("message.correction", shown),
        ("message.delta", {"text": "Globex "}),
    ]
    assert snapshot["parts"] == [
        {"kind": "text", "text": "Acme renews "},
        {"kind": "correction", **shown, "files": [], "reaction": None},
        {"kind": "text", "text": "Globex "},
    ]
    assert [event["payload"] for event in replayed if event["type"] == "message.correction"] == [
        shown
    ]


def _corrected_session(fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed) -> tuple[str, int]:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    fake_openai.reply("Globex stalled in legal.")
    session_id = rpc.call("session.create")["session_id"]
    asked = rpc.call("prompt.submit", {"session_id": session_id, "text": "How are my deals?"})
    hold.wait_reached()
    rpc.event()
    correct_while_held(rpc, session_id, "Globex first", hold, handed)
    rpc.events_until_complete()
    return session_id, asked["message_id"]


def _replace(rpc: Rpc, session_id: str, message_id: int, text: str) -> list[Json]:
    params = {
        "session_id": session_id,
        "text": text,
        "truncate_before_message_id": message_id,
        "confirm_truncate": True,
    }
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    return rpc.events_until_complete()


def test_an_edit_after_a_correction_keeps_it_and_an_edit_before_it_drops_it(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    session_id, first = _corrected_session(fake_openai, rpc, handed)
    fake_openai.reply("Sure.")
    thanks = rpc.call("prompt.submit", {"session_id": session_id, "text": "Thanks"})
    rpc.events_until_complete()
    fake_openai.reply("Initech closes Friday.")

    _replace(rpc, session_id, thanks["message_id"], "Thanks, and Initech?")

    kept = [_said(item)[1].split("\n\n[Now:")[0] for item in conversation(fake_openai.requests[-1])]
    assert kept == [
        "How are my deals?",
        "Acme renews ",
        "Globex first",
        "Globex stalled in legal.",
        "Thanks, and Initech?",
    ]
    assert [part.get("text") for part in _history(rpc, session_id)[1]["parts"]] == [
        "Acme renews ",
        "Globex first",
        "Globex stalled in legal.",
    ]

    fake_openai.reply("Hooli is on track.")
    _replace(rpc, session_id, first, "How is Hooli?")

    assert [(m["role"], m["text"], m["parts"]) for m in _history(rpc, session_id)] == [
        ("rep", "How is Hooli?", []),
        ("atlas", "Hooli is on track.", [{"kind": "text", "text": "Hooli is on track."}]),
    ]
