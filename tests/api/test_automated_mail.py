"""Mail no person wrote to the user (a CI run, a bot's report, a no-reply sender) leaves Atlas
asleep unless the user asked Atlas to watch that thing or it is surely about a buyer or the user's
money, while a person's email still wakes it; the stop is asked only of email and chat, so a
calendar or CRM change still wakes Atlas; a machine's routine report on an open item (a passed
check) holds nothing to act on, unless the item is one the user asked Atlas to watch, while one
surely about a buyer (a signed contract) doesn't; the mail's own marks of a list or a machine
reach the Decision model; and the merge email of a pull request Atlas tracks wakes it to end the
tracking (docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md,
docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md). The scores are the
shape the live server's Decision model gave this mail (2026-11-09): CI failures scored "problem"
about 0.85, "money" about 0.38 (at most 0.55) and "buyer" at most 0.22, and merge emails "nothing
new" about 0.71."""

import json
import time
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import ambient_decision
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ME = "sam@acme.com"
REPO = "esoteria-hq/atlas-agent"
# What GitHub's notification mail carries: a list of its own, and a way off it.
GITHUB = {
    "List-ID": f"{REPO} <atlas-agent.esoteria-hq.github.com>",
    "List-Unsubscribe": "<https://github.com/notifications/unsubscribe/AAB7>",
    "Precedence": "list",
    "X-GitHub-Reason": "ci_activity",
}
CI_RUN = Mail(
    "ci-run",
    sender="Vivek V Kashyap <notifications@github.com>",
    subject=f"[{REPO}] PR run failed: ci - One writer per stored desktop value (feadfc4)",
    text=f"[{REPO}] ci workflow run\r\n\r\nRepository: {REPO}\r\nWorkflow: ci\r\n"
    "Duration: 7 min\r\nStatus: Failure\r\nView results: https://github.com/esoteria-hq/x",
    to=f'"{REPO}" <atlas-agent@noreply.github.com>',
    cc="Ci activity <ci_activity@noreply.github.com>",
    headers=GITHUB,
)
BOT_REPORT = Mail(
    "bot-report",
    sender='"blacksmith-sh[bot]" <notifications@github.com>',
    subject=f"Re: [{REPO}] One writer per stored desktop value (PR #248)",
    text="Blacksmith test report: 2 tests failed in desktop (launch.test.ts). Retried 3 times.",
    to=f'"{REPO}" <atlas-agent@noreply.github.com>',
    headers={**GITHUB, "X-GitHub-Reason": "author"},
)
NO_REPLY = Mail(
    "no-reply",
    sender="Sentry <noreply@md.getsentry.com>",
    subject="New issue: TypeError in launch (atlas-desktop)",
    text="A new issue was seen 14 times in the last hour. This is an automated message.",
    headers={"Auto-Submitted": "auto-generated"},
)
PERSON = Mail(
    "person",
    sender="Dana Reyes <dana@northwind.io>",
    subject="Order form for the pilot",
    text="Hi, can you send the signed order form by Friday? Legal is waiting on it. Dana",
)
MERGED = Mail(
    "merged",
    sender="Vivek V Kashyap <notifications@github.com>",
    subject=f"Re: [{REPO}] One writer per stored desktop value (PR #248)",
    text="Merged #248 into main.\r\n\r\n-- \r\nReply to this email directly, view it on GitHub.",
    to=f'"{REPO}" <atlas-agent@noreply.github.com>',
    headers={**GITHUB, "X-GitHub-Reason": "state_change"},
)
# What a salesperson's tools send on their own, about a buyer or the user's money.
LEAD_FORM = Mail(
    "lead-form",
    sender="HubSpot <noreply@notifications.hubspot.com>",
    subject="New form submission on Contact Sales",
    text="Dana Reyes (dana@northwind.io) submitted Contact Sales.\r\nCompany: Northwind\r\n"
    "Team size: 200\r\nMessage: We'd like a demo for our sales team next week.",
    headers={"Auto-Submitted": "auto-generated", "Precedence": "bulk"},
)
SIGNED = Mail(
    "signed",
    sender="Dana Reyes via DocuSign <dse_NA3@docusign.net>",
    subject="Completed: Northwind pilot order form",
    text="All parties have completed Northwind pilot order form. Dana Reyes signed on "
    "11/11/2026. View the completed document in DocuSign. Do not share this email.",
    headers={"Auto-Submitted": "auto-generated"},
)
PANDADOC_SIGNED = Mail(
    "pandadoc-signed",
    sender="PandaDoc <docs@email.pandadoc.net>",
    subject="Document completed: Globex master services agreement",
    text="Priya Shah (priya@globex.com) has completed Globex master services agreement. All "
    "recipients have signed. Open the document in PandaDoc to download the signed copy.",
    headers={"Auto-Submitted": "auto-generated", "Precedence": "bulk"},
)
BOOKED = Mail(
    "booked",
    sender="Calendly <notifications@calendly.com>",
    subject="New Event: Dana Reyes - 09:00am Thu, Nov 13, 2026 - Northwind demo",
    text="Hi Sam, a new event has been scheduled. Event type: Northwind demo. Invitee: Dana "
    "Reyes (dana@northwind.io). Event date/time: 09:00am Thursday, November 13, 2026.",
    headers={"Auto-Submitted": "auto-generated"},
)
PAYMENT_FAILED = Mail(
    "payment-failed",
    sender="Stripe <failed-payments@stripe.com>",
    subject="Payment of $4,800.00 from Northwind Inc. failed",
    text="A payment of $4,800.00 from Northwind Inc. (billing@northwind.io) for invoice "
    "INV-0042 failed: the card was declined. Stripe will retry in 3 days.",
    headers={"Auto-Submitted": "auto-generated"},
)
CHECK_PASSED = Mail(
    "check-passed",
    sender="Vivek V Kashyap <notifications@github.com>",
    subject=f"[{REPO}] PR run succeeded: ci - One writer per stored desktop value (c0ffee1)",
    text=f"[{REPO}] ci workflow run\r\n\r\nRepository: {REPO}\r\nWorkflow: ci\r\n"
    "Duration: 6 min\r\nStatus: Success",
    to=f'"{REPO}" <atlas-agent@noreply.github.com>',
    headers={**GITHUB, "X-GitHub-Reason": "ci_activity"},
)
# CI mail as the live Decision model scored it, with the stop question it now also answers.
CI_SCORES = {
    "open_item": 0.53,
    "ask_or_promise": 0.63,
    "money": 0.35,
    "buyer": 0.13,
    "problem": 0.87,
    "users_rule": 0.5,
    "nothing_to_act_on": 0.6,
    "nothing_new": 0.56,
    "automated": 0.92,
}


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def connected(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> str:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, ME)
    wait_calls(rpc, fake_openai, 1)
    return account


def arrive(fake_google: FakeGoogle, clock: MovableClock, account: str, *mail: Mail) -> None:
    for each in mail:
        fake_google.mailbox(ME).add(
            replace(
                each,
                to=each.to if "github" in each.to else ME,
                received=int(clock().timestamp() * 1000),
            )
        )
    gmail_tells_atlas(account, clock)


def decided(decision_model: FakeTypeSafe, count: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while len(decision_model.states) < count:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.5)


def outcome(subject: str) -> str:
    """ "woke" once the email with this subject started a Wake-up, else why it was left asleep;
    it waits while the email is decided but not yet admitted or dropped."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        with closing(connect()) as database:
            for task_id, reason, context in database.execute(
                "SELECT task_id,closed_reason,context_json FROM proactive_observations "
                "WHERE source='mail.changed'"
            ):
                ours = json.loads(context).get("message", {}).get("subject") == subject
                if ours and (task_id or reason):
                    return "woke" if task_id else str(reason)
        time.sleep(0.05)
    return "neither woke nor dropped"


def asked_by_the_user(goal: str, text: str, said: str | None = None) -> str:
    """An open item the user asked Atlas to follow, from their own chat, by its id: the chat said
    `said` (else `text`), and Atlas kept the item as `text`."""
    from atlas.store import open_items

    now = time.time()
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=now)
        words = said or text
        message = sessions.add_message(database, "chat", Message("user", words), now=now)
        chat = tasks.begin(
            database,
            session_id="chat",
            message_id=message,
            instruction=words,
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        item = open_items.add(
            database,
            {
                "goal_key": goal,
                "text": text,
                "done_when": "PR #248 merges or closes.",
                "next": "Read its CI results.",
                "waiting_on": "them",
            },
            evidence="The user asked Atlas to watch PR #248.",
            task_id=chat.id,
            now=now,
        ).id
        tasks.finish(database, chat, "completed", now=now, result="Watching PR #248.")
        return item


def test_ci_bot_and_no_reply_mail_leave_atlas_asleep_while_a_persons_email_wakes_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    # Atlas's own item from an earlier CI email: the one that kept every later CI email awake.
    an_open_item("pr-248-ci", "PR #248 (one-writer-per-stored-desktop-value): get its CI green")
    decision_model.by_words = {
        "notifications@github.com": CI_SCORES,
        "noreply@md.getsentry.com": {**CI_SCORES, "open_item": 0.1},
        "dana@northwind.io": {"ask_or_promise": 0.85, "buyer": 0.6, "automated": 0.04},
    }
    fake_openai.reply("Looked into it quietly.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CI_RUN, BOT_REPORT, NO_REPLY, PERSON)
    decided(decision_model, asked + 4)
    wait_calls(rpc, fake_openai, before + 1)

    assert outcome(PERSON.subject) == "woke"
    for mail in (CI_RUN, BOT_REPORT, NO_REPLY):
        why = outcome(mail.subject)
        assert why.startswith("The Decision model found nothing to wake for"), (mail.subject, why)
        assert "no person wrote it to the user" in why, why
    assert len(fake_openai.requests) == before + 1


def test_a_service_saying_its_own_ci_sent_the_mail_settles_that_no_person_wrote_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Live 2026-11-16 (evals/noise): the Decision model scored GitHub's CI mail "automated"
    # 0.29-0.80, so an unwatched failure woke Atlas 4 times in 10 and a passed check on a
    # watched PR read as a person's mail about the item. GitHub says it sent it for CI activity.
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.by_words = {
        "notifications@github.com": {"problem": 0.9, "automated": 0.55, "asked_to_watch": 0.04}
    }
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CI_RUN)
    decided(decision_model, asked + 1)

    why = outcome(CI_RUN.subject)
    assert why.startswith("The Decision model found nothing to wake for"), why
    assert "no person wrote it to the user" in why, why
    assert "automated 1.00" in why, why


def test_another_failed_run_of_a_watched_pr_is_not_asked_as_nothing_new() -> None:
    # Live, the stand-in held a new commit's CI failure as "nothing new" 0.80 because the PR's
    # item had already told the user of an earlier failure (run 2026-11-11-11-28-08-50670).
    from atlas.integrations.typesafe import Noul

    asked = ambient_decision.questions("mail.changed", [])["nothing_new"]

    assert isinstance(asked, Noul)
    assert "A later one of the same kind (another failed run" in asked.instructions


def test_the_decision_model_reads_the_marks_a_list_or_a_machine_leaves_on_mail(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CI_RUN, NO_REPLY)
    decided(decision_model, asked + 2)

    ci = next(state for state in decision_model.states[asked:] if "ci workflow run" in state)
    assert "notifications@github.com" in ci
    assert f"List-Id: {GITHUB['List-ID']}" in ci
    assert "List-Unsubscribe: present" in ci and "Precedence: list" in ci
    assert "unsubscribe/AAB7" not in ci
    sentry = next(state for state in decision_model.states[asked:] if "Sentry" in state)
    assert "Auto-Submitted: auto-generated" in sentry
    assert "automated" in decision_model.asked[-1]


def test_mail_about_a_pr_the_user_asked_atlas_to_watch_still_wakes_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = asked_by_the_user("watch-pr-248", "Watch PR #248's CI for me until it merges.")
    paths.heartbeat_file().write_text("- Watch the Sentry errors on atlas-desktop\n")
    decision_model.by_words = {
        "notifications@github.com": {**CI_SCORES, "asked_to_watch": 0.8},
    }
    fake_openai.reply("Added the red run to the PR's item.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CI_RUN)
    decided(decision_model, asked + 1)

    assert outcome(CI_RUN.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)
    state = decision_model.states[-1]
    assert f"- {item}: Watch PR #248's CI for me until it merges." in state
    assert "the user asked Atlas to follow it" in state
    assert "Watch the Sentry errors on atlas-desktop" in state


def test_the_merge_email_of_a_pr_atlas_tracks_wakes_it_to_end_the_tracking(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.item = an_open_item(
        "pr-248-ci", "PR #248 (one-writer-per-stored-desktop-value): get its CI green"
    )
    decision_model.by_words = {
        "Merged #248 into main": {
            "open_item": 0.6,
            "nothing_to_act_on": 0.6,
            "nothing_new": 0.75,
            "automated": 0.9,
            "ends_item": 0.85,
        },
    }
    fake_openai.reply("Closed the PR's item: it merged.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, MERGED)
    decided(decision_model, asked + 1)

    assert outcome(MERGED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)


def test_the_next_failed_run_of_a_pr_watched_through_its_mail_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # With GitHub not connectable, a PR's CI reaches Atlas only as GitHub's mail, each run's email
    # on a thread of its own naming the PR by its title in its subject alone. Live, the next red
    # run of the PR the user asked to watch stayed asleep (asked_to_watch 0.10, run
    # 2026-11-15-00-00-34-6419): the Decision model read the email without its subject.
    from tests.fakes.fake_openai import ToolCall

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
    fake_openai.reply(ToolCall("UpdateOpenItems", an_item_on(watch, BOT_REPORT.thread_id)))
    fake_openai.reply("I'll tell you when its CI fails, and close it out when it merges.")
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(session, "Keep an eye on PR #248: tell me when its CI fails, close it on merge.")
    assert open_item_texts() == [watch]
    fake_openai.reply("Told the user PR #248's CI failed again.")
    before = len(fake_openai.requests)

    arrive(fake_google, clock, account, CI_RUN)
    decided(decision_model, asked + 2)

    assert CI_RUN.subject in decision_model.states[-1]
    assert outcome(CI_RUN.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)


def test_leads_signed_contracts_bookings_and_customer_payment_failures_still_wake_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.by_words = {
        "notifications@github.com": {**CI_SCORES, "money": 0.55, "buyer": 0.22},
        "hubspot.com": {"buyer": 0.92, "ask_or_promise": 0.6, "automated": 0.96},
        # A signed contract no item tracks, as the live stand-in scored DocuSign's.
        "docusign.net": {"buyer": 0.98, "money": 0.1, "automated": 0.99, "nothing_to_act_on": 0.8},
        "pandadoc.net": {"buyer": 0.95, "money": 0.2, "automated": 0.98, "nothing_to_act_on": 0.85},
        "calendly.com": {"date": 0.95, "buyer": 0.88, "automated": 0.96},
        "stripe.com": {"money": 0.93, "problem": 0.8, "buyer": 0.6, "automated": 0.98},
    }
    for _ in range(5):
        fake_openai.reply("Looked into it quietly.")
    sales = (LEAD_FORM, SIGNED, PANDADOC_SIGNED, BOOKED, PAYMENT_FAILED)
    asked = len(decision_model.states)

    arrive(fake_google, clock, account, CI_RUN, BOT_REPORT, *sales)
    decided(decision_model, asked + 7)

    for mail in sales:
        assert outcome(mail.subject) == "woke", mail.subject
    for mail in (CI_RUN, BOT_REPORT):
        assert "no person wrote it to the user" in outcome(mail.subject), mail.subject


def test_a_check_passed_email_about_a_pr_the_user_asked_to_watch_in_chat_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Atlas, not the Decision model, decides whether a passed check on what the user asked it to
    # watch is worth telling them.
    account = connected(rpc, browser, fake_google, fake_openai)
    # Jev's scores for a passed check on a PR the user follows to hear of its failures: its stops
    # would leave it asleep, but it is about what the user asked Atlas to watch.
    decision_model.item = asked_by_the_user(
        "watch-pr-248", "Watch PR #248's CI for me: tell me when it fails, until it merges."
    )
    decision_model.by_words = {
        "notifications@github.com": {
            "open_item": 0.61,
            "asked_to_watch": 0.06,
            "automated": 0.9,
            "nothing_to_act_on": 0.84,
        },
    }
    fake_openai.reply("PR #248's checks passed; nothing to tell the user yet.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CHECK_PASSED)
    decided(decision_model, asked + 1)

    assert outcome(CHECK_PASSED.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 1)


def test_an_item_atlas_opened_from_a_wake_up_is_not_marked_as_the_users(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from tests.api.open_item_writes import file_call
    from tests.api.tracked_items import TRACKED
    from tests.fakes.fake_openai import ToolCall

    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.yes = {"ask_or_promise": 0.85}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply("Kept the pilot handoff as an item.")
    fake_openai.reply("Read the pilot dates.")
    asked, before = len(decision_model.states), len(fake_openai.requests)
    arrive(fake_google, clock, account, PERSON)
    decided(decision_model, asked + 1)
    wait_calls(rpc, fake_openai, before + 2)

    arrive(fake_google, clock, account, replace(PERSON, thread_id="later", subject="Pilot dates"))
    decided(decision_model, asked + 2)

    state = decision_model.states[-1]
    assert TRACKED["text"] in state
    assert "the user asked Atlas to follow it" not in state


def an_item_on(text: str, *threads: str) -> Any:
    """UpdateOpenItems's call adding an item whose Sources name these email threads, as the live
    model wrote them (kind · account · thread id)."""
    from tests.api.open_item_writes import file_call

    return file_call(
        {
            "action": "add",
            "text": text,
            "done_when": "It is over.",
            "waiting_on": "user",
            "evidence": "Read the email.",
            "source_refs": [
                {"source": "email", "connection_id": ME, "resource": thread} for thread in threads
            ],
        }
    )


def tool_outputs(fake_openai: FakeOpenAI) -> list[str]:
    return [
        str(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]


def open_item_texts() -> list[str]:
    with closing(connect()) as database:
        return [row[0] for row in database.execute("SELECT text FROM open_items")]


def test_a_wake_up_opens_no_item_on_mail_no_person_wrote_that_was_left_asleep(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Live, the watched PR's merge email woke Atlas, and that Wake-up opened "main red after #512
    # merged, documents.keep erroring in prod" on the Sentry alert the stop had dropped, beside
    # the PR's own threads (runs 2026-11-11-11-09-33-19497, 2026-11-11-11-59-48-10869).
    from tests.fakes.fake_openai import ToolCall

    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.by_words = {
        "noreply@md.getsentry.com": {**CI_SCORES, "open_item": 0.1},
        "dana@northwind.io": {"ask_or_promise": 0.85, "buyer": 0.6, "automated": 0.04},
    }
    asked = len(decision_model.states)
    arrive(fake_google, clock, account, NO_REPLY)
    decided(decision_model, asked + 1)
    assert "no person wrote it" in outcome(NO_REPLY.subject)
    sentry = "documents.keep erroring in production"
    fake_openai.reply(ToolCall("UpdateOpenItems", an_item_on(sentry, PERSON.thread_id, "no-reply")))
    fake_openai.reply(ToolCall("UpdateOpenItems", an_item_on("Send Dana the order form", "person")))
    fake_openai.reply("Kept Dana's ask.")
    before = len(fake_openai.requests)

    arrive(fake_google, clock, account, PERSON)
    decided(decision_model, asked + 2)
    wait_calls(rpc, fake_openai, before + 3)

    refused, written = tool_outputs(fake_openai)
    assert NO_REPLY.subject in json.loads(refused)["error"], refused
    assert json.loads(written)["item"]["text"] == "Send Dana the order form"
    assert open_item_texts() == ["Send Dana the order form"]


def test_a_wake_up_may_open_an_item_on_mail_the_user_asked_atlas_to_watch(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connected(rpc, browser, fake_google, fake_openai)
    paths.heartbeat_file().write_text("- Watch the CI of PR #248\n")
    decision_model.by_words = {"notifications@github.com": {**CI_SCORES, "asked_to_watch": 0.8}}
    fake_openai.reply(ToolCall("UpdateOpenItems", an_item_on("PR #248's CI is red", "ci-run")))
    fake_openai.reply("Kept the red run.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, CI_RUN)
    decided(decision_model, asked + 1)
    wait_calls(rpc, fake_openai, before + 2)

    assert open_item_texts() == ["PR #248's CI is red"], tool_outputs(fake_openai)


def test_the_user_can_open_an_item_in_chat_on_mail_left_asleep(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from tests.api.open_item_steps import perform

    account = connected(rpc, browser, fake_google, fake_openai)
    decision_model.by_words = {"noreply@md.getsentry.com": CI_SCORES}
    asked = len(decision_model.states)
    arrive(fake_google, clock, account, NO_REPLY)
    decided(decision_model, asked + 1)
    assert "no person wrote it" in outcome(NO_REPLY.subject)

    session = rpc.call("session.create")["session_id"]
    written = perform(fake_openai, rpc, session, an_item_on("Sentry's TypeError", "no-reply"))

    assert written["item"]["text"] == "Sentry's TypeError", written


def test_a_calendar_change_still_wakes_atlas_when_the_model_calls_it_automated(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from datetime import timedelta

    from tests.api.test_google_events import calendar_read, calendar_tells_atlas, configured
    from tests.fakes.google_calendar import Event

    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    decision_model.yes = {"date": 0.95, "buyer": 0.6, "automated": 0.95}
    fake_google.calendar("rep@acme.com").add(  # allow-word: rep (the account `configured` signs in)
        Event(
            "northwind-demo",
            "Northwind demo (moved to Thursday)",
            clock() + timedelta(days=2),
            clock() + timedelta(days=2, hours=1),
            attendees=[("dana@northwind.io", "accepted")],
            organizer="dana@northwind.io",
        )
    )
    fake_openai.reply("Noted the demo's new time.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    calendar_tells_atlas(account, clock)
    decided(decision_model, asked + 1)

    wait_calls(rpc, fake_openai, before + 1)


def test_a_moved_meeting_shows_the_decision_model_when_it_started_before(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from datetime import UTC, timedelta

    from tests.api.test_google_events import calendar_read, calendar_tells_atlas, configured
    from tests.fakes.google_calendar import Event

    calendar = fake_google.calendar("rep@acme.com")  # allow-word: rep (`configured`'s account)
    was = (clock() + timedelta(days=2)).replace(microsecond=0)
    calendar.add(Event("northwind-demo", "Northwind demo", was, was + timedelta(hours=1)))
    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    decision_model.yes = {"date": 0.95}
    fake_openai.reply("Noted the demo's new time.")
    asked = len(decision_model.states)

    calendar.move("northwind-demo", was + timedelta(days=1), was + timedelta(days=1, hours=1))
    calendar_tells_atlas(account, clock)
    decided(decision_model, asked + 1)

    assert f'"previous_start": "{was.astimezone(UTC).isoformat()}"' in decision_model.states[-1]


def test_a_crm_deal_moving_stage_still_wakes_atlas_when_the_model_calls_it_automated(
    rpc: Rpc, decision_model: FakeTypeSafe
) -> None:
    from atlas.store import connections, observations
    from atlas.store.observations import Observation

    decision_model.yes = {"buyer": 0.9, "money": 0.8, "automated": 0.95}
    asked = len(decision_model.states)
    with closing(connect()) as database:
        crm = connections.save_connection(
            database, provider="hubspot", address=ME, name="Sam", scopes=(), now=time.time()
        )
        receipt = observations.receive(
            database,
            Observation(
                source="business.changed",
                connection_id=crm.id,
                resource="crm:deal:1",
                version="2",
                occurred_at=time.time(),
                context={"preview": "Deal Northwind pilot moved from Proposal to Negotiation."},
            ),
            time.time(),
        )
    decided(decision_model, asked + 1)

    with closing(connect()) as database:
        woke = database.execute(
            "SELECT woke FROM ambient_decisions WHERE observation_id=?", (receipt.id,)
        ).fetchone()
    assert woke == (1,)
