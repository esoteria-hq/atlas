"""A watch that ends is its Open item: asked in chat to watch a pull request through GitHub's mail,
Atlas keeps the item, and no routine polls for it beside the item, whichever of the two the run
saves first, on a schedule or on mail's events, with an end or without one; the item's news still
wakes it. A recurring report the same turn asks for is saved beside it, a report on the item's own
deal included
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md, `api/one_watch.py`)."""

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api import test_automated_mail
from tests.api.model_calls import wait_calls
from tests.api.open_item_writes import file_call
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automated_mail import (
    BOT_REPORT,
    CI_RUN,
    CI_SCORES,
    REPO,
    an_item_on,
    arrive,
    connected,
    decided,
    open_item_texts,
    outcome,
    tool_outputs,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_typesafe import FakeTypeSafe

decision_model = test_automated_mail.decision_model
app_options = test_automated_mail.app_options


def _saved_routine(request: dict[str, Any]) -> str:
    """The id of the routine an earlier UpdateRoutine call in this request's run saved."""
    for part in request["input"]:
        if part.get("type") == "function_call_output" and '"routine": {' in str(part["output"]):
            return str(json.loads(part["output"])["routine"]["id"])
    raise AssertionError("No routine was saved in this run.")


# A mail event routine saved first is refused for Gmail not watching yet in this world, before
# any item exists, so that case runs the item first only.
@pytest.mark.parametrize(
    ("routine_first", "routine"),
    [
        (False, "mailbox"),
        (True, "mailbox"),
        (False, "no-end"),
        (True, "no-end"),
        (False, "mail-event"),
    ],
    ids=[
        "item-first-mailbox",
        "routine-first-mailbox",
        "item-first-no-end",
        "routine-first-no-end",
        "item-first-mail-event",
    ],
)
def test_a_pr_watched_through_its_mail_is_its_open_item_and_no_routine_polls_for_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
    routine_first: bool,
    routine: str,
) -> None:
    # Live, the chat kept the PR's item and also saved a routine polling the mailbox for
    # GitHub's mail every 30 minutes until mid-December, the item first (run
    # 2026-11-15-18-21-08-71400) or the routine first (run 2026-11-15-19-02-32-67334), or a
    # two-hourly one with no end at all (run 2026-11-15-19-58-14-51208), or waiting on GitHub's
    # mail with no end (run 2026-11-16-06-12-59-75899): the item's sources already wake it on
    # that mail, and its Next check is its timer.
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.by_words = {
        "PR run failed: ci - One writer per stored desktop value": {
            **CI_SCORES,
            "asked_to_watch": 0.8,
        },
        "notifications@github.com": CI_SCORES,
    }
    asked = len(decision_model.states)
    arrive(fake_google, clock, account, BOT_REPORT)
    decided(decision_model, asked + 1)
    watch = f"Watch PR #248 in {REPO}, One writer per stored desktop value"
    item = ToolCall("UpdateOpenItems", an_item_on(watch, BOT_REPORT.thread_id))
    ends = (clock() + timedelta(days=30)).replace(tzinfo=None).isoformat(timespec="minutes")
    poll: dict[str, Any] = {
        "name": "PR #248 CI watch",
        "prompt": "Tell me when PR #248's CI fails, and end this watch once it merges.",
        "description": "Watches GitHub's mail about PR #248 and tells you when its CI fails.",
        "schedule": "*/30 * * * *",
        "trigger": {
            "type": "mail",
            "connection_id": account,
            "sent_by": ["notifications@github.com"],
        },
        "ends_at": ends,
    }
    if routine == "no-end":
        poll = {key: value for key, value in poll.items() if key not in {"trigger", "ends_at"}} | {
            "schedule": "0 */2 * * *"
        }
    if routine == "mail-event":
        poll = {key: value for key, value in poll.items() if key not in {"schedule", "ends_at"}} | {
            "trigger": {
                "type": "event",
                "source": "mail.changed",
                "connection_id": account,
                "sent_by": ["notifications@github.com"],
            }
        }
    if routine_first:
        creates(fake_openai, poll)
        fake_openai.reply(item)
        fake_openai.reply(
            ToolCall(
                "UpdateRoutine",
                lambda request: {"action": "delete", "id": _saved_routine(request)},
            )
        )
        fake_openai.reply(item)
    else:
        fake_openai.reply(item)
        creates(fake_openai, poll)
    fake_openai.reply("I'll tell you when its CI fails, and close it out when it merges.")
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(session, "Keep an eye on PR #248: tell me when its CI fails, close it on merge.")

    assert open_item_texts() == [watch]
    assert [r["name"] for r in rpc.call("routine.list")["routines"]] == []
    refused = next(
        json.loads(output)["error"]
        for output in tool_outputs(fake_openai)
        if "Nothing w" in output and "Next check" in output
    )
    assert ("PR #248 CI watch" if routine_first else watch) in refused, refused
    fake_openai.reply("Told the user PR #248's CI failed again.")
    before = len(fake_openai.requests)

    arrive(fake_google, clock, account, CI_RUN)
    decided(decision_model, asked + 2)

    assert outcome(CI_RUN.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)


_REPORTS = {
    "pipeline": {
        "name": "Monday pipeline summary",
        "prompt": "Summarize my pipeline: deals that moved last week, deals gone quiet, and the "
        "next steps due this week.",
        "description": "A pipeline summary every Monday at 9.",
        "schedule": "0 9 * * 1",
    },
    # About the very deal the item follows up: a report, not a watch, though it names Acme.
    "same-deal": {
        "name": "Acme renewal status",
        "prompt": "Write me where the Acme renewal stands: the latest from Acme, the quote, and "
        "what is next. Results go to me; send it even when nothing changed.",
        "description": "Where the Acme renewal stands, every Monday at 9.",
        "schedule": "0 9 * * 1",
    },
    # A watch, but of another deal: it repeats nothing of the Acme item.
    "other-deal-watch": {
        "name": "Globex reply watch",
        "prompt": "Look whether Globex has answered our demo offer and tell me when they have.",
        "description": "Looks for Globex's answer every hour during the day.",
        "schedule": "0 8-18 * * *",
    },
}


@pytest.mark.parametrize("routine_first", [False, True], ids=["item-first", "routine-first"])
@pytest.mark.parametrize("about", list(_REPORTS))
def test_a_recurring_report_asked_for_beside_an_open_item_is_saved(
    rpc: Rpc, fake_openai: FakeOpenAI, routine_first: bool, about: str
) -> None:
    # One chat turn asks for both: the follow-up is an Open item, and the Monday report is a
    # routine the user asked for. Live, "send me where Acme stands every Monday" beside the Acme
    # item was refused for naming Acme.
    follow_up = "Follow up with Acme on the renewal quote"
    item = ToolCall(
        "UpdateOpenItems",
        file_call(
            {
                "action": "add",
                "text": follow_up,
                "done_when": "Acme answers on the renewal quote.",
                "waiting_on": "user",
                "evidence": "The user asked to track it.",
            }
        ),
    )
    report = _REPORTS[about]
    if routine_first:
        creates(fake_openai, report)
        fake_openai.reply(item)
    else:
        fake_openai.reply(item)
        creates(fake_openai, report)
    fake_openai.reply("Tracking the Acme follow-up, and your report comes Mondays at 9.")
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(
        session,
        "Add a follow-up with Acme to my open items, and send me a report every Monday at 9.",
    )

    assert open_item_texts() == [follow_up]
    assert [r["name"] for r in rpc.call("routine.list")["routines"] if not r["built_in"]] == [
        report["name"]
    ], [output for output in tool_outputs(fake_openai) if "Nothing w" in output]
