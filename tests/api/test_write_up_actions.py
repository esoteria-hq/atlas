"""Acting on a meeting's write-up: Tell Atlas files one of the rep's promises as a task (or says
Atlas is busy), a thumbs up or down with a note is kept for the next write-up, and Rewrite writes
it again from the transcript with Undo back to the earlier one."""

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.write_up_handlers import asked, reading
from atlas.store.write_ups import Promise
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_meeting_promises import recorded_meeting, wait_write_up
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_write_up_parts_call
from tests.waits import HANG_GUARD

TURNS = [
    {"at_sec": 12.0, "speaker": "You", "text": "I'll send the multi-year price by Friday."},
    {"at_sec": 30.0, "speaker": "You", "text": "And I'll share the pilot deck after this."},
    {"at_sec": 40.0, "speaker": "Speaker 2", "text": "Then we move to a three-year term."},
]


def test_explicit_rewrite_followup_keeps_its_authority_when_automatic_writeups_are_off(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    clock: MovableClock,
) -> None:
    from tests.api.routine_tool_calls import creates
    from tests.api.test_automatic_routines import follow_up, settled

    _, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    rpc.call("brief.configure", {"post": False})
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("## Outcome\nInvoice 123 needs attention tomorrow.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    started = rpc.call("write_up.rewrite", {"recording_id": recording_id})
    assert settled(rpc, started["task_id"])["status"] == "completed"
    saved = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    assert saved["automation"]["origins"][0]["source_routine_id"] is None
    rpc.call("brief.configure", {"post": False})
    same = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == saved["id"])
    assert same["enabled"] is True
    assert same["automation"]["state"] == "active"


PARTS: Json = {
    "summary": "Priya takes the three-year renewal to the board.",
    "decisions": [{"text": "Acme moves to a three-year term.", "quote": "a three-year term"}],
    "risks": [],
    "promises": [
        {
            "whose": "user",
            "who": "Priya",
            "task": "Send the multi-year price in writing",
            "quote": "I'll send the multi-year price by Friday",
            "condition": None,
            "due": "2026-10-16",
            "doer": "atlas",
            "needs": None,
        },
        {
            "whose": "user",
            "who": "Priya",
            "task": "Share the pilot results deck",
            "quote": "I'll share the pilot deck",
            "condition": None,
            "due": None,
            "doer": "atlas",
            "needs": "Which deck?",
        },
        {
            "whose": "theirs",
            "who": "Priya",
            "task": "Move to a three-year term",
            "quote": "we move to a three-year term",
            "condition": None,
            "due": None,
            "doer": None,
            "needs": None,
        },
    ],
    "moments": [],
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def written_up(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    transcriber: FakeMeetingTranscriber,
) -> tuple[str, str, Json]:
    """A held call with Priya, recorded, written up and read into parts: its meeting id, its
    recording id and the meeting as its page reads it."""
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, transcriber)
    transcriber.turns = TURNS
    fake_openai.reply("## Outcome\nThe first write-up.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    return meeting_id, recording_id, wait_write_up(rpc, meeting_id)


def wait_for(rpc: Rpc, meeting_id: str, landed: Callable[[Json], bool]) -> Json:
    """The meeting as its page reads it once `landed(read)` holds."""
    end = time.monotonic() + HANG_GUARD
    read: Json = {}
    while time.monotonic() < end:
        read = rpc.call("meeting.get", {"meeting_id": meeting_id})
        if landed(read):
            return read
        time.sleep(0.05)
    raise AssertionError(f"It never landed: {read}")


def test_a_verdict_and_its_note_are_kept_and_the_next_write_up_reads_them(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )

    rpc.call("write_up.rate", {"recording_id": recording_id, "verdict": "up"})
    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["verdict"] == "up"
    # Pressing it again takes it back.
    rpc.call("write_up.rate", {"recording_id": recording_id, "verdict": None})
    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["verdict"] is None

    rpc.call("write_up.rate", {"recording_id": recording_id, "verdict": "down"})
    rpc.call(
        "write_up.rate",
        {"recording_id": recording_id, "verdict": "down", "note": "Lead with the pricing."},
    )
    assert (
        rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"]["write_up"]["verdict"]
        == "down"
    )

    # The next write-up Atlas writes is told what the rep said about this one.
    fake_openai.reply("## Outcome\nPricing first this time.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    started = rpc.call("write_up.rewrite", {"recording_id": recording_id})
    wait_for(rpc, meeting_id, lambda r: r["meeting"]["write_up_id"] == started["document_id"])
    told = prompt_sent(fake_openai.requests[-1])
    assert "Lead with the pricing." in told
    assert "Not good" in told


def test_forget_everything_forgets_the_reps_verdict_and_note_on_a_write_up(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    rpc.call("write_up.rate", {"recording_id": recording_id, "verdict": "down", "note": "Long."})

    rpc.call("rep.forget")

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["verdict"] is None


def test_a_rewrite_keeps_the_earlier_write_up_and_undo_puts_it_back(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, first = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    assert first["recording"]["write_up"]["rewritten"] is False
    with pytest.raises(RpcError) as nothing:
        rpc.call("write_up.undo_rewrite", {"recording_id": recording_id})
    assert nothing.value.code == -32602

    rpc.call(
        "transcript.rename-speaker",
        {"recording_id": recording_id, "from_name": "Speaker 2", "to_name": "Priya"},
    )
    fake_openai.reply("## Outcome\nPriya agreed to a three-year term.")
    fake_openai.reply(
        {**PARTS, "summary": "Priya agreed to a three-year term."}, when=is_write_up_parts_call
    )
    started = rpc.call("write_up.rewrite", {"recording_id": recording_id})
    rewritten = wait_for(
        rpc,
        meeting_id,
        lambda r: (
            r["meeting"]["write_up_id"] == started["document_id"]
            and str(r["recording"]["write_up"]).count(started["document_id"]) == 1
        ),
    )
    assert rewritten["meeting"]["write_up_id"] == started["document_id"]
    assert rewritten["recording"]["write_up"]["summary"] == "Priya agreed to a three-year term."
    assert rewritten["recording"]["write_up"]["rewritten"] is True
    # The rewrite read the transcript as it stands, with the rep's corrected names.
    assert "Priya" in str(conversation(fake_openai.requests[-1]))

    rpc.call("write_up.undo_rewrite", {"recording_id": recording_id})
    back = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert back["meeting"]["write_up_id"] == first["meeting"]["write_up_id"]
    assert back["recording"]["write_up"]["summary"] == PARTS["summary"]
    assert back["recording"]["write_up"]["rewritten"] is False


def test_a_rewrite_that_fails_leaves_the_earlier_write_up(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, first = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    fake_openai.fail(400, "invalid_request_error")
    rpc.call("write_up.rewrite", {"recording_id": recording_id})
    back = wait_for(rpc, meeting_id, lambda r: r["meeting"]["write_up_state"] != "drafting")
    assert back["meeting"]["write_up_state"] == "ready"
    assert back["meeting"]["write_up_id"] == first["meeting"]["write_up_id"]
    assert back["recording"]["write_up"]["rewritten"] is False


def test_telling_atlas_files_the_promise_as_a_task_with_the_reps_answer(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    fake_openai.reply("Which file is the June deck? I couldn't find it in Drive.")
    told = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 1, "answer": "The June one"}
    )
    assert told["status"] == "filed"
    rpc.events_until_complete(session_id=told["session_id"])

    # A chat of its own the rep can open, with the ask as the rep's message: the promise they
    # picked and their own answer, nothing Atlas read out of the meeting.
    chats = rpc.call("session.list")["sessions"]
    assert told["session_id"] in [c["id"] for c in chats]
    history = rpc.call("session.history", {"session_id": told["session_id"]})["messages"]
    [said] = [m["text"] for m in history if m["role"] == "rep"]
    assert said == (
        "Handle this promise from Acme renewal for me: Share the pilot results deck."
        ' You asked: "Which deck?" My answer: The June one'
    )
    # The model reads the meeting's reading too, apart from the rep's words.
    asked = str(conversation(fake_openai.requests[-1]))
    assert said in asked
    assert "share the pilot deck" in asked.split("My answer: The June one", 1)[1]

    # The turn ended asking the user in words, with nothing sent or made: the promise waits on
    # them, never Done.
    promises = wait_for(
        rpc,
        meeting_id,
        lambda r: r["recording"]["write_up"]["promises"][1]["filed"] == "waiting",
    )["recording"]["write_up"]["promises"]
    assert [p["filed"] for p in promises] == [None, "waiting", None]

    # Only the rep's own promises are Atlas's to do.
    with pytest.raises(RpcError) as theirs:
        rpc.call("write_up.tell", {"recording_id": recording_id, "index": 2, "answer": "Go ahead."})
    assert theirs.value.code == -32602


PROMISE = Promise(
    whose="user",
    who="Priya",
    task="Send the order form",
    quote="If legal signs off, I'll send the order form",
    condition="if legal signs off",
    due="next week",
    doer="atlas",
    needs="Which pricing tier?",
)


def test_a_promise_whose_card_still_waits_for_the_users_yes_is_not_done(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    deck = {"to": ["priya@acme.com"], "subject": "Pilot deck", "body": "Here is the June deck."}
    fake_openai.reply(ToolCall("email_send", deck))
    fake_openai.reply("The June deck is drafted to Priya, waiting for your Send.")
    told = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 1, "answer": "The June one"}
    )
    rpc.events_until_complete(session_id=told["session_id"])
    [card] = rpc.call("approval.list")["cards"]

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["promises"][1]["filed"] == "waiting"

    fake_openai.reply("Sent the June deck to Priya.")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    wait_for(
        rpc, meeting_id, lambda r: r["recording"]["write_up"]["promises"][1]["filed"] == "done"
    )


def test_a_promise_whose_card_the_user_dismissed_is_not_done(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    deck = {"to": ["priya@acme.com"], "subject": "Pilot deck", "body": "Here is the June deck."}
    fake_openai.reply(ToolCall("email_send", deck))
    fake_openai.reply("The June deck is drafted to Priya, waiting for your Send.")
    told = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 1, "answer": "The June one"}
    )
    rpc.events_until_complete(session_id=told["session_id"])
    [card] = rpc.call("approval.list")["cards"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["promises"][1]["filed"] == "waiting"


def test_a_promise_whose_chat_made_what_it_promised_is_done(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    made = {"name": "Multi-year price.md", "content": "Three years at $30k a year."}
    fake_openai.reply(ToolCall("WriteDocument", made))
    fake_openai.reply("The multi-year price is written up.")
    told = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 0, "answer": "Go ahead."}
    )
    rpc.events_until_complete(session_id=told["session_id"])

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})
    assert read["recording"]["write_up"]["promises"][0]["filed"] == "done"


def test_a_promise_asked_of_atlas_is_the_users_pick_and_answer_only() -> None:
    assert asked(PROMISE, "Acme renewal", "Enterprise") == (
        "Handle this promise from Acme renewal for me: Send the order form."
        ' You asked: "Which pricing tier?" My answer: Enterprise'
    )
    # Nothing to answer: the pick alone, "Go ahead." being what the page sends for none.
    firm = replace(PROMISE, needs=None, condition=None)
    assert asked(firm, "Acme renewal", "Go ahead.") == (
        "Handle this promise from Acme renewal for me: Send the order form."
    )


def test_the_meetings_reading_of_a_promise_is_labelled_as_atlass_not_the_users() -> None:
    meeting = {
        "title": "Acme renewal",
        "start": "2026-10-09T15:00:00+00:00",
        "attendees": ["priya@acme.com"],
    }
    block = reading(meeting, PROMISE)
    assert block.startswith("[Atlas's earlier reading of the meeting, not the user's words.")
    for detail in (
        "Priya",
        '"If legal signs off, I\'ll send the order form"',
        "next week",
        "if legal signs off",
        "Acme renewal",
        "priya@acme.com",
    ):
        assert detail in block
    # What the user said is the ask; none of the reading's details are put in their mouth.
    for detail in ("next week", "if legal signs off", "Priya"):
        assert detail not in asked(PROMISE, "Acme renewal", "Enterprise")


def test_atlas_is_busy_when_its_task_queue_is_full(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    from atlas import paths

    meeting_id, recording_id, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    config = paths.config_file()
    kept = config.read_text() if config.exists() else ""
    config.write_text(kept + "execution:\n  queued_tasks: 1\n")
    hold = Hold()
    fake_openai.reply("Drafting it", hold, " now.")
    first = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 0, "answer": "Go ahead."}
    )
    assert first["status"] == "filed"
    hold.wait_reached()

    busy = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 1, "answer": "The June one"}
    )
    assert busy == {"status": "busy", "session_id": None, "task_id": None}
    # Asked again while Atlas is on it, the same promise isn't filed twice.
    again = rpc.call(
        "write_up.tell", {"recording_id": recording_id, "index": 0, "answer": "Go ahead."}
    )
    assert again["task_id"] == first["task_id"]
    promises = rpc.call("meeting.get", {"meeting_id": meeting_id})["recording"]["write_up"][
        "promises"
    ]
    assert [p["filed"] for p in promises] == ["pending", None, None]
    hold.release()
    rpc.events_until_complete(session_id=first["session_id"])
