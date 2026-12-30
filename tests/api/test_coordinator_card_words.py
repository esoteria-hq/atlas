"""The Coordinator's card words and what it learns the user from."""

import time
from collections.abc import Callable

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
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
    asked = [body for body in fake_openai.side_requests if is_coordinator_call(body)]
    if not asked:
        return []
    return [
        str(item["output"])
        for item in conversation(asked[-1])
        if item["type"] == "function_call_output"
    ]


def test_show_report_refuses_words_that_break_the_cards_parts_and_keeps_good_ones(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(_DRAFTED)
    broken = [
        {"report": 1, "text": "## Acme\n- no reply"},
        {"report": 1, "text": "The executor Subagent found no reply."},
        {"report": 1, "text": "Acme's $90,000 renewal has had no reply."},
        {"report": 1, "your_move": "Call Dana.\nThen email Priya."},
        {"report": 1, "title": "Atlas checked Acme's renewal"},
    ]
    reworded = {
        "report": 1,
        "title": "Atlas PR #474 merged; #472 is still open",
        "text": "Acme hasn't replied about the renewal since Tuesday's call.",
        "your_move": "Call Dana today so the renewal doesn't slip past month end.",
    }
    for args in [*broken, reworded]:
        fake_openai.reply(ToolCall("ShowReport", args), when=is_coordinator_call)
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc)})["task_id"]

    _until(lambda: len(_answers(fake_openai)) == 6)
    answers = _answers(fake_openai)
    assert "headings or list marks" in answers[0]
    assert "machinery" in answers[1]
    assert "$90,000" in answers[2]
    assert "one sentence on one line" in answers[3]
    assert "never Atlas as its subject" in answers[4]
    assert "shown" in answers[5]
    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert card["title"] == reworded["title"]
    assert card["communication"] == reworded["text"]
    assert card["your_move"] == reworded["your_move"]


def test_each_report_shows_what_the_user_did_with_the_routines_last_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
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


def test_show_report_accepts_null_your_move_and_keeps_drafted_value(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Acme renewal update",
                "text": _DRAFTED,
                "your_move": "Follow up with Dana.",
                "category": "answer",
                "reason": "Renewal is waiting.",
            },
        )
    )
    fake_openai.reply(
        ToolCall("ShowReport", {"report": 1, "your_move": None}),
        when=is_coordinator_call,
    )
    fake_openai.reply("Shown.", when=is_coordinator_call)
    task_id = rpc.call("routine.run", {"routine_id": _routine(rpc)})["task_id"]

    _until(lambda: len(_answers(fake_openai)) == 1)
    assert '"shown": 1' in _answers(fake_openai)[0]
    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert card["your_move"] == "Follow up with Dana."
