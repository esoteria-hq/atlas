"""A schedule that watches a mailbox asks it, by code, whether mail from whom it watches came in
since its last run, before waking the model: nothing new finishes quiet with no model call, as a
watched page or feed does; new mail wakes the run with what came."""

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_routine_memory import completed
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

USER = "vivek@esoteria.ai"


def _run(rpc: Rpc, routine_id: str) -> dict[str, object]:
    return completed(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])


def test_a_mailbox_watch_wakes_the_model_only_for_new_mail_from_whom_it_watches(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mailbox = fake_google.mailbox(USER)
    mailbox.add(Mail("t-1", "Ana <ana@brightwater.com>", "Pilot scope", received=1_000))
    connection = connect_google(rpc, browser, fake_google, USER)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Brightwater email watch",
            "instruction": "Tell me what Brightwater wrote.",
            "trigger": {
                "kind": "schedule",
                "cron": "*/15 * * * *",
                "timezone": "UTC",
                "watches": [
                    {"kind": "mail", "connection_id": connection, "sent_by": ["brightwater.com"]}
                ],
            },
        },
    )["routine"]

    baseline, unchanged = _run(rpc, routine["id"]), _run(rpc, routine["id"])
    mailbox.add(Mail("t-2", "Sam <sam@elsewhere.com>", "Lunch?", received=2_000))
    other_mail = _run(rpc, routine["id"])
    assert fake_openai.requests == []
    assert (baseline["result"], unchanged["result"], other_mail["result"]) == (
        "Baseline recorded; watching for changes.",
        "Checked; source unchanged.",
        "Checked; source unchanged.",
    )

    mailbox.add(Mail("t-3", "Ana <ana@brightwater.com>", "Signed order form", received=3_000))
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply("Ana sent the signed order form.")
    woken = _run(rpc, routine["id"])

    assert woken["result"] == "Ana sent the signed order form."
    assert "Signed order form" in str(fake_openai.requests[0]["input"])


def _watching(rpc: Rpc, connection: str, sent_by: list[str]) -> str:
    """A schedule watching the mailbox for mail from `sent_by`; its id."""
    return rpc.call(
        "routine.save",
        {
            "name": "Brightwater email watch",
            "instruction": "Tell me what Brightwater wrote.",
            "trigger": {
                "kind": "schedule",
                "cron": "*/15 * * * *",
                "timezone": "UTC",
                "watches": [{"kind": "mail", "connection_id": connection, "sent_by": sent_by}],
            },
        },
    )["routine"]["id"]


def test_the_users_own_reply_in_a_watched_thread_wakes_nothing_but_the_senders_next_does(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mailbox = fake_google.mailbox(USER)
    mailbox.add(
        Mail(
            "t-1",
            "Ana <ana@brightwater.com>",
            "Pilot scope",
            date="Thu, 05 Nov 2026 09:30:00 +0000",
            received=1_000,
        )
    )
    routine_id = _watching(
        rpc, connect_google(rpc, browser, fake_google, USER), ["brightwater.com"]
    )
    _run(rpc, routine_id)

    # The user's reply, as Atlas's send from their mailbox is too.
    mailbox.add(
        Mail(
            "t-1",
            f"Vivek <{USER}>",
            "Re: Pilot scope",
            to="Ana <ana@brightwater.com>",
            date="Thu, 05 Nov 2026 10:00:00 +0000",
            received=2_000,
            labels=("SENT",),
        )
    )
    replied = _run(rpc, routine_id)

    assert fake_openai.requests == []
    assert replied["result"] == "Checked; source unchanged."

    mailbox.add(
        Mail(
            "t-1",
            "Ana <ana@brightwater.com>",
            "Re: Pilot scope",
            date="Thu, 05 Nov 2026 11:00:00 +0000",
            received=3_000,
        )
    )
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply("Ana answered about the pilot scope.")
    woken = _run(rpc, routine_id)

    assert woken["result"] == "Ana answered about the pilot scope."


def test_mail_the_user_sends_is_no_change_to_a_watch_of_anyone(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mailbox = fake_google.mailbox(USER)
    mailbox.add(Mail("t-1", "Ana <ana@brightwater.com>", "Pilot scope", received=1_000))
    routine_id = _watching(rpc, connect_google(rpc, browser, fake_google, USER), [])
    _run(rpc, routine_id)

    mailbox.add(
        Mail(
            "t-2",
            f"Vivek <{USER}>",
            "Quarterly review",
            to="Sam <sam@elsewhere.com>",
            date="Thu, 05 Nov 2026 10:00:00 +0000",
            received=2_000,
            labels=("SENT",),
        )
    )
    sent = _run(rpc, routine_id)

    assert fake_openai.requests == []
    assert sent["result"] == "Checked; source unchanged."
