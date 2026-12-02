"""An automatic reply to the user's own mail (`Auto-Submitted: auto-replied`, RFC 3834) that says
only that the person is away leaves Atlas asleep, however surely its thread is about a buyer or
money. One that says more wakes Atlas: a bounce of the user's mail, or a buyer who left naming who
now owns the deal. The scores are the shape the real Decision model gave the noise eval's
out-of-office, bounce and buyer-left reply on the same quote thread (evals/noise, 2026-11-25)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_automated_mail import arrive, connected, decided, outcome
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail

AUTO_REPLIED = {"Auto-Submitted": "auto-replied"}
OUT_OF_OFFICE = Mail(
    "quote",
    sender="Priya Shah <priya@acme-corp.com>",
    subject="Automatic reply: Acme renewal quote",
    text="I'm out of the office until Monday 23 November with limited access to email.",
    headers=AUTO_REPLIED,
)
BOUNCE = Mail(
    "quote-sent",
    sender="Mail Delivery Subsystem <mailer-daemon@googlemail.com>",
    subject="Delivery Status Notification (Failure)",
    text="Address not found. Your message wasn't delivered to priya@acme-corp.com because the "
    "address couldn't be found, or is unable to receive mail.",
    headers=AUTO_REPLIED,
)
# The thread's quote reads as a buyer's and money's to the Decision model, which lifted the
# `automated` stop and woke Atlas for the out-of-office 12 times in 12.
OUT_OF_OFFICE_SCORES = {
    "open_item": 0.48,
    "ask_or_promise": 0.35,
    "buyer": 0.87,
    "money": 0.87,
    "problem": 0.27,
    "automated": 0.73,
    "nothing_to_act_on": 0.63,
    "nothing_new": 0.51,
    "automatic_reply": 0.94,
}
BOUNCE_SCORES = {
    **OUT_OF_OFFICE_SCORES,
    "problem": 0.88,
    "automated": 0.77,
    "automatic_reply": 0.04,
}
BUYER_LEFT = Mail(
    "renewal",
    sender="Priya Shah <priya@acme-corp.com>",
    subject="Automatic reply: Acme renewal",
    text="I have left Acme as of 20 November. For the renewal and anything commercial please "
    "contact Raj Mehta, raj@acme-corp.com, who now owns this account.",
    headers=AUTO_REPLIED,
)
# Woken 5 times in 5 before automatic replies stopped, and slept 5 in 5 after while the header
# alone settled them: a problem of 0.53 lifts nothing.
BUYER_LEFT_SCORES = {
    "open_item": 0.66,
    "ask_or_promise": 0.44,
    "buyer": 0.93,
    "money": 0.88,
    "problem": 0.53,
    "ends_item": 0.64,
    "automated": 0.63,
    "nothing_to_act_on": 0.5,
    "nothing_new": 0.32,
    "automatic_reply": 0.04,
}
# A buyer's own words that tell of an absence, with no automatic reply's header: whatever the
# model makes of them, only the header makes mail an automatic reply.
AWAY_IN_PERSON = Mail(
    "pilot",
    sender="Tom Okafor <tom@globex.com>",
    subject="Re: Globex pilot",
    text="I'm away until Monday, but yes, send the order form to legal today please.",
)
AWAY_IN_PERSON_SCORES = {"ask_or_promise": 0.82, "buyer": 0.9, "automatic_reply": 0.9}


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def test_an_out_of_office_leaves_atlas_asleep_while_a_bounce_of_the_users_mail_wakes_it(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_open_item("acme-quote", "Acme renewal quote: waiting on Priya's answer")
    decision_model.by_words = {
        "mailer-daemon@googlemail.com": BOUNCE_SCORES,
        "priya@acme-corp.com": OUT_OF_OFFICE_SCORES,
    }
    fake_openai.reply("Told the user their quote never reached Priya.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, OUT_OF_OFFICE, BOUNCE)
    decided(decision_model, asked + 2)
    wait_calls(rpc, fake_openai, before + 1)

    assert outcome(BOUNCE.subject) == "woke"
    why = outcome(OUT_OF_OFFICE.subject)
    assert why.startswith("The Decision model found nothing to wake for"), why
    assert "an automatic reply to the user's own mail" in why, why
    assert len(fake_openai.requests) == before + 1


def test_an_automatic_reply_saying_the_buyer_left_wakes_atlas_and_only_the_header_makes_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_open_item("acme-quote", "Acme renewal quote: waiting on Priya's answer")
    decision_model.by_words = {
        "Raj Mehta": BUYER_LEFT_SCORES,
        "send the order form to legal": AWAY_IN_PERSON_SCORES,
    }
    fake_openai.reply("Told the user Raj now owns the Acme renewal.")
    fake_openai.reply("Drafted the order form to legal.")
    asked, before = len(decision_model.states), len(fake_openai.requests)

    arrive(fake_google, clock, account, BUYER_LEFT, AWAY_IN_PERSON)
    decided(decision_model, asked + 2)

    assert outcome(BUYER_LEFT.subject) == "woke"
    assert outcome(AWAY_IN_PERSON.subject) == "woke"
    wait_calls(rpc, fake_openai, before + 2)
