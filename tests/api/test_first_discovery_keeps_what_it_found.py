"""First discovery keeps what a batch found: a finding citing a conversation of the mailbox's month
outside its batch, or quoting its message a little differently, is put right rather than refused,
a refusal names what the batch holds and why, and a batch whose run waits on the user holds up
no other (live 2026-11-07 to 11-11: 38 of 43 publish calls refused on two profiles, half of them
for a conversation outside the batch, and one batch a day while each run's card waited)."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.tools.action_decision.floor import MANY_PEOPLE
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_first_discovery import app_options, discovery_result, settled_discovery
from tests.fakes.clock import MovableClock
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import quiet_for, until

__all__ = ["app_options"]

QUOTE = "We approved the pilot. Please send the order form."


def _mail(clock: MovableClock, thread: str, text: str, days: float, **more: Any) -> Mail:
    return Mail(
        thread,
        sender=more.pop("sender", "buyer@buyer.com"),
        to=more.pop("to", "dana@acme.com"),
        subject="Pilot next steps",
        text=text,
        received=int((clock().timestamp() - days * 86400) * 1000),
        **more,
    )


def _four_newer(box: Any, clock: MovableClock) -> None:
    """Four quiet conversations newer than the rest: the first batch's whole."""
    for number in range(4):
        box.add(_mail(clock, f"quiet-{number}", "Thanks, noted.", 4 + number / 10))


def _published(fake: FakeOpenAI) -> list[str]:
    """What each PublishFirstDiscovery call answered, in order."""
    calls: dict[str, str] = {}
    answers: dict[str, str] = {}
    for body in fake.requests:
        for item in body.get("input", []):
            if item.get("type") == "function_call" and item.get("name") == "PublishFirstDiscovery":
                calls[item["call_id"]] = item["name"]
            if item.get("type") == "function_call_output":
                answers[item["call_id"]] = str(item["output"])
    return [answers[call] for call in calls if call in answers]


def test_a_finding_in_the_mailboxs_month_but_another_batch_is_kept(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    box = fake_google.mailbox("dana@acme.com")
    _four_newer(box, clock)
    box.add(_mail(clock, "pilot", QUOTE, 6))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "pilot"}))
    script_discovery(fake_openai, discovery_result("pilot", QUOTE))

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc, count=1)
    (finding,) = state["findings"]
    assert finding["thread_id"] == "pilot"
    # The first batch's run (the four quiet conversations) found it, its citation kept.
    with closing(connect()) as database:
        (first,) = database.execute("SELECT task_id FROM discovery_batches ORDER BY rowid LIMIT 1")
    assert finding["task_id"] == first[0]


def test_a_batch_whose_finding_is_elsewhere_is_checked_and_the_next_batch_is_new_mail(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-11 (verify run 2026-11-11-18-05-36-38886) three batches in a row were the same
    four conversations: the first run's finding cited a conversation outside its batch, so the
    four it was given stayed unchecked and were handed out again."""
    box = fake_google.mailbox("dana@acme.com")
    _four_newer(box, clock)
    box.add(_mail(clock, "pilot", QUOTE, 6))
    for number in range(4):
        box.add(_mail(clock, f"older-{number}", "Thanks, noted.", 7 + number / 10))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "pilot"}))
    script_discovery(fake_openai, discovery_result("pilot", QUOTE))
    fake_openai.fallback_reply(
        "Nothing else here qualifies.",
        when=lambda body: any(t["name"] == "PublishFirstDiscovery" for t in body.get("tools", [])),
    )

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    until(lambda: [a for a in rpc.call("discovery.status")["accounts"] if a["complete"]])
    state = settled_discovery(rpc, count=1)
    assert [finding["thread_id"] for finding in state["findings"]] == ["pilot"]
    with closing(connect()) as database:
        given = [
            json.loads(row[0])
            for row in database.execute("SELECT threads_json FROM discovery_batches ORDER BY rowid")
        ]
    assert given[:2] == [
        [f"quiet-{number}" for number in range(4)],
        [f"older-{number}" for number in range(4)],
    ], given
    handed = [thread for batch in given for thread in batch]
    assert len(handed) == len(set(handed)), given
    assert state["accounts"][0]["checked"] == 9


def test_a_conversation_outside_the_mailboxs_month_is_refused_naming_the_batch(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    box = fake_google.mailbox("dana@acme.com")
    box.add(_mail(clock, "pilot", QUOTE, 4))
    box.add(_mail(clock, "old", "Please send the renewal terms.", 45))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "old"}))
    script_discovery(fake_openai, discovery_result("old", "Please send the renewal terms."))
    script_discovery(fake_openai, discovery_result("pilot", QUOTE))

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc, count=1)
    assert [finding["thread_id"] for finding in state["findings"]] == ["pilot"]
    refused = _published(fake_openai)[0]
    assert "pilot" in refused and "30 days" in refused


@pytest.mark.parametrize(
    "texts,cited",
    [
        (["We approved the pilot.\nPlease send   the order form."], "pilot-1"),
        (["Thanks for the call.", QUOTE], "pilot-1"),
    ],
    ids=["spacing", "another-message"],
)
def test_a_quote_that_differs_from_its_message_is_put_right(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    texts: list[str],
    cited: str,
) -> None:
    box = fake_google.mailbox("dana@acme.com")
    for number, text in enumerate(texts):
        box.add(_mail(clock, "pilot", text, 5 - number))
    script_discovery(fake_openai, discovery_result("pilot", QUOTE, message_id=cited))

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc, count=1)
    (finding,) = state["findings"]
    assert " ".join(finding["quote"].split()) == QUOTE
    assert finding["quote"] in texts[-1]


def test_a_deadline_quoted_across_a_line_break_is_its_messages_words(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-11 (verify run 2026-11-11-15-51-01-87368) a hard-wrapped request was refused
    twice: its quote, then its deadline, given with a space where the mail broke the line."""
    text = "Could you send the order form by\nMonday, 5 October?"
    fake_google.mailbox("dana@acme.com").add(_mail(clock, "pilot", text, 5))
    script_discovery(
        fake_openai,
        discovery_result(
            "pilot",
            "Could you send the order form by Monday, 5 October?",
            due_at="2026-10-05T17:00:00+00:00",
            deadline_quote="by Monday, 5 October",
        ),
    )

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc, count=1)
    assert [finding["quote"] for finding in state["findings"]] == [text]
    (card,) = rpc.call("execution.list")["cards"]
    assert "> Could you send the order form by\n> Monday, 5 October?" in card["communication"]


def test_a_quoted_message_put_in_the_bin_is_refused_saying_so(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    box = fake_google.mailbox("dana@acme.com")
    box.add(_mail(clock, "pilot", "Thanks for the call.", 5))
    box.add(_mail(clock, "pilot", QUOTE, 4, labels=("TRASH",)))
    script_discovery(fake_openai, discovery_result("pilot", QUOTE, message_id="pilot-2"))
    fake_openai.reply("The request was binned; nothing else qualifies.")

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc)
    assert state["findings"] == []
    assert "bin" in _published(fake_openai)[0]


def test_a_batch_whose_run_waits_on_the_user_holds_up_no_other(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-07 to 11-11 each batch's run waited a day on its draft card, so one batch ran
    a day."""
    box = fake_google.mailbox("dana@acme.com")
    _four_newer(box, clock)
    box.add(_mail(clock, "pilot", QUOTE, 6))
    fake_openai.reply(
        ToolCall(
            "SendEmail",
            {
                "to": [f"buyer-{number}@buyer.com" for number in range(MANY_PEOPLE + 1)],
                "subject": "Pilot next steps",
                "body": "Noted.",
            },
        )
    )
    fake_openai.reply("Prepared the note; it waits on the user.")
    script_discovery(fake_openai, discovery_result("pilot", QUOTE))

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    state = settled_discovery(rpc, count=1)
    assert [finding["thread_id"] for finding in state["findings"]] == ["pilot"]
    assert "waiting" in {task["status"] for task in rpc.call("task.list")["tasks"]}
    assert box.sent == []


def test_a_batch_whose_run_waits_on_the_model_is_not_checked(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """The model held (its account out of credit) is no decision of the user's: the batch it
    holds stays unlooked-at, and the month isn't marked checked with nothing found."""
    box = fake_google.mailbox("dana@acme.com")
    _four_newer(box, clock)
    box.add(_mail(clock, "pilot", QUOTE, 6))
    fake_openai.fail(402, message="Insufficient Balance")

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    until(lambda: [t for t in rpc.call("task.list")["tasks"] if t["wait_reason"] == "model"])

    def went_on() -> bool:
        (account,) = rpc.call("discovery.status")["accounts"]
        return account["checked"] > 0 or len(rpc.call("task.list")["tasks"]) > 1

    assert quiet_for(3, went_on)
