"""The Decision model decides which ambient app changes wake Atlas (.scratch/proactivity/spec.md):
any yes question at 0.3 or more wakes it unless a stop question reaches 0.7; "nothing to act on"
never stops a change about an open item; a failed decision wakes Atlas; it reads the change's
words, the open items, the user's rules and their standing checks (HEARTBEAT.md); its wake starts
the Wake-up with no Coordinator run between; and Promotions mail reaches it, marked as filed there
(docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md,
docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md)."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.store.db import connect
from tests.api.event_routine_cases import warm
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(yes={"buyer": 0.4})


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def decided(decision_model: FakeTypeSafe, count: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while len(decision_model.states) < count:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.5)


def reasons() -> list[str]:
    with closing(connect()) as database:
        return [
            row[0]
            for row in database.execute(
                "SELECT closed_reason FROM proactive_observations WHERE closed_reason IS NOT NULL"
            )
        ]


def test_one_yes_question_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    fake_openai.reply("Looked into it quietly.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Buyer")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)
    # Its wake is the decision: the Wake-up starts, and the Coordinator never sees the change.
    assert "Buyer" in str(fake_openai.requests[-1]["input"])
    assert not any(is_coordinator_call(body) for body in fake_openai.side_requests)


@pytest.mark.parametrize(
    "scores",
    [
        {},
        {"buyer": 0.5, "nothing_to_act_on": 0.8},
        {"money": 0.9, "users_rule": 0.9},
        {"ask_or_promise": 0.6, "nothing_new": 0.75},
    ],
)
def test_a_change_the_decision_model_leaves_asleep_never_becomes_work(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
    scores: dict[str, float],
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    decision_model.yes = scores
    before, asked = len(fake_openai.requests), len(decision_model.states)
    assert deliver(browser, clock, payload("Asleep")).status_code == 202
    decided(decision_model, asked + 1)
    assert len(fake_openai.requests) == before
    assert any(
        reason.startswith("The Decision model found nothing to wake for") for reason in reasons()
    )


def test_bulk_mail_about_an_open_item_still_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    decision_model.item = an_open_item("digest-follow-up", "Follow the deal the digest is about.")
    decision_model.yes = {"open_item": 0.5, "nothing_to_act_on": 0.9}
    fake_openai.reply("Looked into it quietly.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Digest")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)


def test_a_failed_decision_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    decision_model.fails = True
    fake_openai.reply("Looked into it quietly.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Outage")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)


def test_the_decision_model_reads_the_change_the_open_items_the_rules_and_the_standing_checks(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    item = an_open_item("pilot", "Confirm Friday for the pilot.")
    paths.memory_file().write_text(
        "# MEMORY\n\n## Preferences\n- Don't tell me about CI unless it blocks a release.\n"
    )
    (paths.memory_file().parent / "HEARTBEAT.md").write_text("- Watch for charges over $100\n")
    asked = len(decision_model.states)
    assert deliver(browser, clock, payload("Read")).status_code == 202
    decided(decision_model, asked + 1)
    state = decision_model.states[-1]
    assert f"- {item}: Confirm Friday for the pilot." in state
    assert "Don't tell me about CI unless it blocks a release." in state
    assert "- Watch for charges over $100" in state
    assert "which_item" in decision_model.asked[-1]


def test_a_change_a_routine_owns_never_reaches_the_decision_model(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    from tests.api.event_routine_cases import event_routine

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    event_routine(rpc, account, "Invoice")
    decision_model.yes = {}
    fake_openai.reply("Prepared the invoice.")
    before, asked = len(fake_openai.requests), len(decision_model.states)
    assert deliver(browser, clock, payload("Owned")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)
    assert len(decision_model.states) == asked


def test_the_item_the_decision_model_picked_reaches_the_wake_up_as_a_hint(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    decision_model.item = an_open_item("pilot", "Confirm Friday for the pilot.")
    fake_openai.reply("Looked into it quietly.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Hint")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)
    hint = f"let this change wake you guessed it is about Open item {decision_model.item}"
    assert hint in str(fake_openai.requests[-1]["input"])
    assert "ends it" not in str(fake_openai.requests[-1]["input"])


def test_the_decision_models_verdict_that_the_change_ends_its_item_reaches_the_wake_up(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    """Live runs 2026-11-15-19-19-48-5244 and 2026-11-15-20-14-43-79265: the Decision model
    scored ends_item 0.95 for PR #512's merge against the watch on it, and the Wake-up heard only
    which item it guessed."""
    warm(rpc, browser, fake_slack, fake_openai, clock)
    decision_model.item = an_open_item("pr-512", "Watch PR #512 until it merges.")
    decision_model.yes = {"ends_item": 0.95}
    fake_openai.reply("Looked into it quietly.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Merged")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)
    sent = str(fake_openai.requests[-1]["input"])
    assert (
        f"guessed it is about Open item {decision_model.item} and judged that the change ends "
        "it (ends_item 0.95)"
    ) in sent
    assert "closes_item" in sent


def test_the_decision_model_reads_what_the_slack_message_says(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    said = json.loads(payload("Words"))
    said["event"]["text"] = "Can you send the signed PO by Friday?"
    asked = len(decision_model.states)
    assert deliver(browser, clock, json.dumps(said).encode()).status_code == 202
    decided(decision_model, asked + 1)
    assert "Can you send the signed PO by Friday?" in decision_model.states[-1]


def test_the_decision_model_reads_the_email_the_notice_is_about() -> None:
    from atlas.api import ambient_decision
    from atlas.store.observations import Observation

    def sent(message_id: str, text: str) -> dict[str, object]:
        return {"message_id": message_id, "sender": "dana@example.com", "text": text}

    thread = {
        "messages": [
            sent("m1", "Two before."),
            sent("m2", "One before."),
            sent("m3", "This one: please confirm Friday. " + "z" * 2500),
            sent("m4", "A later reply that came in after."),
        ]
    }
    change = Observation("mail.changed", "c", "m3", "m3", 0.0, {"current_thread": thread})
    words = ambient_decision.words(change)
    assert words.index("This one: please confirm Friday.") < words.index("One before.")
    assert "z" * 1900 in words and "Two before." in words
    assert "A later reply" not in words


def test_the_decision_model_reads_an_email_and_the_two_before_it_trimmed() -> None:
    from atlas.api import ambient_decision
    from atlas.store.observations import Observation

    def sent(text: str) -> dict[str, object]:
        return {"sender": "dana@example.com", "to": "me@example.com", "date": "Mon", "text": text}

    thread = {
        "subject": "PO",
        "messages": [
            sent("Oldest, left out."),
            sent("Two before: the PO is approved. " + "x" * 900),
            sent("One before: who signs it?"),
            {**sent("My unsent reply."), "draft": "never sent"},
            sent("Newest: can you send it Friday? " + "y" * 3000),
        ],
    }
    change = Observation("mail.changed", "c", "m", "m", 0.0, {"current_thread": thread})
    words = ambient_decision.words(change)
    assert words.index("Newest: can you send it Friday?") < words.index("One before")
    assert "y" * 1900 in words and "y" * 2100 not in words
    assert "Two before: the PO is approved." in words and "x" * 900 not in words
    assert "Oldest, left out." not in words and "My unsent reply." not in words


def test_a_promotion_reaches_the_decision_model_which_reads_where_gmail_filed_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    decision_model.yes = {}
    asked = len(decision_model.states)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "sale-thread",
            sender="Deals <offers@shop.example>",
            subject="40% off",
            text="Our biggest sale of the year ends tonight.",
            received=int(clock().timestamp() * 1000),
            labels=("INBOX", "CATEGORY_PROMOTIONS"),
        )
    )
    gmail_tells_atlas(account, clock)
    decided(decision_model, asked + 1)
    state = decision_model.states[-1]
    assert "Gmail filed it under Promotions." in state
    assert "biggest sale" in state
    assert len(fake_openai.requests) == 1


@pytest.mark.parametrize(
    ("header", "reason"),
    [("X-GitHub-Reason", "ci_activity"), ("X-GitLab-NotificationReason", "pipeline")],
)
def test_the_decision_model_reads_why_a_service_says_it_sent_the_email(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
    header: str,
    reason: str,
) -> None:
    # Live 2026-11-16 (evals/noise, inbox-day): GitHub's CI mail comes under a person's name,
    # and Jev scored it automated 0.68 in two runs, just under the stop; GitHub's own reason for
    # sending it is the evidence that settles it.
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)
    decision_model.yes = {}
    asked = len(decision_model.states)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "ci-thread",
            sender="Vivek V Kashyap <notifications@github.com>",
            subject="[acme/app] PR run failed: ci - Pilot pricing (9b1c2e7)",
            text="ci workflow run. Status: Failure.",
            received=int(clock().timestamp() * 1000),
            headers={header: reason},
        )
    )
    gmail_tells_atlas(account, clock)
    decided(decision_model, asked + 1)
    assert f"Sent because (the service's own reason): {reason}" in decision_model.states[-1]


def test_an_invitations_event_is_read_beside_its_words() -> None:
    from atlas.api import ambient_decision
    from atlas.store.observations import Observation

    invitation = {
        "kind": "updated invitation",
        "title": "Daily catch-up",
        "next": {"start": "2026-11-03T22:30:00+05:30"},
    }
    thread = {
        "messages": [
            {
                "sender": "akash@northwind.io",
                "date": "2026-10-27T15:45:02+05:30",
                "text": "Daily from 9:30pm to 10:30pm",
                "invitation": invitation,
            }
        ]
    }
    change = Observation("mail.changed", "c", "m", "m", 0.0, {"current_thread": thread})

    words = ambient_decision.words(change)

    assert "Daily from 9:30pm to 10:30pm" in words
    assert json.dumps(invitation) in words


def test_the_decision_model_reads_the_users_own_words_for_an_item_they_asked_for(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    # Live 2026-11-16 (evals/noise, pr-watch): the chat kept the watch as the pull request's title,
    # its ask ("tell me when its CI fails") left out, and Jev guessed 0.45-0.52 that the user asked
    # to hear of a passed check; told the user's words, it scores 0.06-0.10.
    from tests.api.test_automated_mail import asked_by_the_user

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)
    asked_by_the_user(
        "watch-pr-512",
        "PR #512 acme/app - Pilot pricing page",
        said="Keep an eye on PR #512: tell me when its CI fails, and close it out when it merges.",
    )
    decision_model.yes = {}
    asked = len(decision_model.states)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "ci-thread",
            sender="GitHub <notifications@github.com>",
            subject="[acme/app] PR run succeeded: ci - Pilot pricing page (PR #512)",
            text="ci workflow run. Status: Success.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    decided(decision_model, asked + 1)
    assert "tell me when its CI fails" in decision_model.states[-1]


def test_a_bare_thank_you_is_asked_as_nothing_new() -> None:
    # evals/noise thanks-nothing-to-do on the real Decision model (2026-11-25): "Thanks!" scored
    # nothing_new 0.66-0.75 against the 0.7 stop and ask_or_promise 0.24-0.35 against the 0.3 yes,
    # and woke Atlas 5 times in 32.
    from atlas.api import ambient_decision
    from atlas.integrations.typesafe import Noul

    asked = ambient_decision.questions("mail.changed", [])["nothing_new"]

    assert isinstance(asked, Noul)
    assert "it only thanks or acknowledges what came before" in asked.instructions
