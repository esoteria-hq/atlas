"""The Coordinator's card words and what it learns the user from: its prompt opens with Grok Bot's
safety preamble and says each part of a card (heading, text, next move) in Grok Bot's writing
rules; ShowReport refuses a rewording that breaks them; each report shows what became of the
last cards from the same routine, so a dismissal is something it can see; and it is told when
to read the Rolodex."""

import time
from collections.abc import Callable

from atlas.harness import chat_sections
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD

_WEEKLY = {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"}
_DRAFTED = "Acme's renewal has had no reply since the call on Tuesday."


def _routine(rpc: Rpc) -> str:
    saved = rpc.call(
        "routine.save",
        {"name": "Renewals", "instruction": "Review renewals", "trigger": _WEEKLY},
    )
    return saved["routine"]["id"]


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _coordinator_runs(fake_openai: FakeOpenAI) -> list[Json]:
    return [
        body
        for body in fake_openai.side_requests
        if is_coordinator_call(body) and len(conversation(body)) == 1
    ]


def _answers(fake_openai: FakeOpenAI) -> list[str]:
    """What each of the Coordinator's tool calls gave back, in order: its newest request carries
    every answer so far."""
    asked = [body for body in fake_openai.side_requests if is_coordinator_call(body)]
    if not asked:
        return []
    return [
        str(item["output"])
        for item in conversation(asked[-1])
        if item["type"] == "function_call_output"
    ]


def test_the_coordinator_opens_with_the_safety_preamble_and_learns_each_part_of_a_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_DRAFTED)
    rpc.call("routine.run", {"routine_id": _routine(rpc)})
    _until(lambda: bool(_coordinator_runs(fake_openai)))

    told = str(prompt_sent(_coordinator_runs(fake_openai)[0]))
    assert told.startswith(chat_sections.SAFETY)
    assert told.index("You are Atlas's Coordinator") > len(chat_sections.SAFETY)
    for part in ("- Heading (title):", "- Text:", "- Next move (your_move):"):
        assert part in told
    assert 'never headline fragments, "label: value" lines' in told
    assert "## People and companies" in told and "SearchRolodex" in told


def test_show_report_refuses_words_that_break_the_cards_parts_and_keeps_good_ones(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_DRAFTED)
    broken = [
        {"report": 1, "text": "## Acme\n- no reply"},
        {"report": 1, "text": "The executor Subagent found no reply."},
        {"report": 1, "text": "Acme's $90,000 renewal has had no reply."},
        {"report": 1, "your_move": "Call Dana.\nThen email Priya."},
    ]
    reworded = {
        "report": 1,
        "text": "Acme hasn't replied about the renewal since Tuesday's call.",
        "your_move": "Call Dana today so the renewal doesn't slip past month end.",
    }
    for args in [*broken, reworded]:
        fake_openai.reply(ToolCall("ShowReport", args), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc)})["task_id"]

    _until(lambda: len(_answers(fake_openai)) == 5)
    answers = _answers(fake_openai)
    assert "headings or list marks" in answers[0]
    assert "machinery" in answers[1]
    assert "$90,000" in answers[2]
    assert "one sentence on one line" in answers[3]
    assert "shown" in answers[4]
    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert card["communication"] == reworded["text"]
    assert card["your_move"] == reworded["your_move"]


def test_each_report_shows_what_the_user_did_with_the_routines_last_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """The prompt's "once the user dismisses something" needs the dismissal in front of it."""
    routine_id = _routine(rpc)
    fake_openai.reply(_DRAFTED)
    first = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    _until(lambda: [c["id"] for c in rpc.call("execution.list")["cards"]] == [first])
    rpc.call("execution.attention", {"task_id": first, "action": "dismiss"})

    fake_openai.reply("Acme's renewal still has had no reply.")
    rpc.call("routine.run", {"routine_id": routine_id})
    _until(lambda: len(_coordinator_runs(fake_openai)) == 2)

    later = str(conversation(_coordinator_runs(fake_openai)[1])[0]["content"])
    assert "What became of this routine's last cards, newest first:" in later
    assert "the user dismissed it" in later
    first_message = str(conversation(_coordinator_runs(fake_openai)[0])[0]["content"])
    assert "What became of" not in first_message
