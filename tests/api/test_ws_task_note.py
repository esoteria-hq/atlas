"""The Task note is a short status card (.scratch/context-and-cache/spec.md, The Task note): a step
still in the history is named by its call, tool and status; a step a summary covers keeps one line
and where its whole outcome is saved; the rep's directions are never cut silently; the whole note
stays under 12,000 characters."""

import re

from atlas.harness import session_context
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Rpc
from tests.api.test_ws_compression import LONG_BRIEF, PAST_THE_THRESHOLD, SUMMARY
from tests.api.tool_runs import tool_output
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_note, task_state
from tests.fakes.side_calls import is_compression_call

NOTE_LIMIT = 12_000


def test_forty_steps_in_the_history_are_named_without_their_outcomes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The note written when the task resumes after the user's answer names its steps so far.
    fake_openai.reply(
        *(
            ToolCall("SearchPastChats", {"query": f"Account {n}"}, call_id=f"look-{n}")
            for n in range(40)
        )
    )
    fake_openai.reply(ask("Which of them first?", ["Acme", "Globex"]))
    fake_openai.reply("Acme first.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Look up all forty accounts")

    rpc.submit(session_id, "Acme")

    note = task_note(fake_openai.requests[-1])
    assert len(note) < NOTE_LIMIT
    steps = task_state(fake_openai.requests[-1])["recorded_steps"]
    assert [step["call_id"] for step in steps][:40] == [f"look-{n}" for n in range(40)]
    assert [step["tool"] for step in steps][40:] == ["SendToUser"]
    assert all(set(step) == {"call_id", "tool", "status", "at"} for step in steps)
    assert all(step["at"] for step in steps)


def test_a_step_a_summary_covers_keeps_one_line_and_where_its_outcome_is_saved(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme renewal"}, call_id="early"))
    fake_openai.reply(
        LONG_BRIEF,
        ToolCall("SearchPastChats", {"query": "Acme"}, call_id="later"),
        usage=PAST_THE_THRESHOLD,
    )
    fake_openai.reply(SUMMARY, when=is_compression_call)
    fake_openai.reply("Brief written.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Brief me on Acme, then reread your first search")

    assert any(is_compression_call(body) for body in fake_openai.side_requests)
    steps = task_state(fake_openai.requests[-1])["recorded_steps"]
    [early] = [step for step in steps if isinstance(step, str) and "early" in step]
    assert re.match(r"early SearchPastChats completed at \S+: ", early)
    path = re.search(r"saved as (saved/[a-z0-9-]+\.txt)", early)
    assert path is not None
    named: list[dict[str, str]] = [step for step in steps if not isinstance(step, str)]
    [later] = [step for step in named if step["call_id"] == "later"]
    assert (later["tool"], later["status"]) == ("SearchPastChats", "completed")
    fake_openai.reply(ToolCall("Read", {"path": path[1]}, call_id="whole"))
    fake_openai.reply("Read it.")
    rpc.submit(session_id, "Read that first search again")
    assert "Acme renewal" in str(tool_output(fake_openai, "whole"))


def test_long_directions_keep_the_newest_words_and_say_where_the_rest_is(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    hold = Hold()
    fake_openai.reply("Working on ", hold, "the Acme renewal.")
    fake_openai.reply("Noted both.")
    session_id = rpc.call("session.create")["session_id"]
    first = "Context for the Acme renewal: " + "the buyer wants a pilot first. " * 90
    second = "And the latest: " + "keep pricing at the list rate. " * 70 + "END-OF-DIRECTIONS"

    rpc.call("prompt.submit", {"session_id": session_id, "text": first})
    hold.wait_reached()
    assert correct_while_held(rpc, session_id, second, hold, handed)["status"] == "steered"
    rpc.events_until_complete(session_id=session_id)

    note = task_note(fake_openai.requests[-1])
    assert len(note) < NOTE_LIMIT
    directions = task_state(fake_openai.requests[-1])["user_directions"]
    assert directions[-1]["text"] == second
    assert re.fullmatch(
        r"\[Earlier directions: \d+ characters, saved as saved/[a-z0-9-]+\.txt\]", directions[0]
    )
    assert sum(len(item["text"]) for item in directions[1:]) <= 4_000


def test_each_call_is_the_one_before_plus_what_happened_since_with_the_note_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-10-21 a note rebuilt after the history on every call kept OpenAI from caching
    # past the first reasoning item: 13K of up to 132K tokens read from the cache.
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}, call_id="look"))
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")

    first, second = (request["input"] for request in fake_openai.requests[-2:])
    assert second[: len(first)] == first
    assert [item["type"] for item in second[len(first) :]] == [
        "function_call",
        "function_call_output",
    ]
    # The session context first; then the Task note, once.
    assert second[0]["content"].startswith(session_context.OPEN)
    notes = [item for item in second[1:] if item.get("role") == "developer"]
    assert len(notes) == 1 and notes[0]["content"].startswith("[CURRENT TASK]")
