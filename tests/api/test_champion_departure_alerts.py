"""Integration tests for champion departure alerts through Gmail observers, ambient decision,
and execution.list RPC."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import db, rolodex_pages
from atlas.store.rolodex_pages import Change
from tests.api.rpc import Rpc
from tests.api.test_automated_mail import arrive, connected, decided, outcome
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.waits import until

AUTO_REPLIED = {"Auto-Submitted": "auto-replied"}
STOPPED_AUTOMATED = {
    "open_item": 0.4,
    "buyer": 0.5,
    "money": 0.5,
    "automated": 1.0,
    "nothing_to_act_on": 1.0,
}
STOPPED_AUTO_REPLY = {
    "open_item": 0.5,
    "buyer": 0.85,
    "money": 0.85,
    "automated": 0.9,
    "automatic_reply": 1.0,
}


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(
        by_words={
            "mailer-daemon@googlemail.com": STOPPED_AUTOMATED,
            "postmaster@acme.com": STOPPED_AUTOMATED,
            "priya@acme.com": STOPPED_AUTO_REPLY,
        }
    )


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def _seed_acme_champion() -> None:
    rolodex_pages.write(
        [
            Change(
                "companies/acme.md",
                "---\n"
                "kind: company\n"
                "name: Acme Corp\n"
                "domains:\n"
                "  - acme.com\n"
                "deals:\n"
                "  - name: Acme Enterprise\n"
                "    stage: negotiating\n"
                "    amount: 120000\n"
                "    currency: USD\n"
                "    people:\n"
                "      - people/priya-shah\n"
                "updated: 2026-12-01\n"
                "---\n\n# Acme Corp\n",
            ),
            Change(
                "people/priya-shah.md",
                "---\n"
                "kind: person\n"
                "name: Priya Shah\n"
                "handles:\n"
                "  - priya@acme.com\n"
                "company: companies/acme\n"
                "title: VP Engineering\n"
                "relationship: prospect\n"
                "updated: 2026-12-01\n"
                "---\n\n# Priya Shah\n",
            ),
        ],
        by="atlas",
        why="seed champion and open deal",
        from_code=True,
    )


def _cards(rpc: Rpc) -> list[dict[str, Any]]:
    result: dict[str, Any] = rpc.call("execution.list")
    return list(result["cards"])


def _pending_observations() -> int:
    with closing(db.connect()) as database:
        row = database.execute(
            "SELECT COUNT(*) FROM proactive_observations "
            "WHERE source IN ('mail.changed', 'graph.mail') "
            "AND stage NOT IN ('admitted', 'cancelled')"
        ).fetchone()
        return int(row[0])


def _handled_mail_count() -> int:
    with closing(db.connect()) as database:
        row = database.execute(
            "SELECT COUNT(*) FROM proactive_observations "
            "WHERE source IN ('mail.changed', 'graph.mail') AND stage IN ('admitted', 'cancelled')"
        ).fetchone()
        return int(row[0])


def test_hard_bounce_bypasses_automated_stop_and_surfaces_urgent_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    _seed_acme_champion()
    asked_before = len(decision_model.states)
    calls_before = len(fake_openai.requests)

    bounce = Mail(
        "acme-bounce-1",
        sender="Mail Delivery Subsystem <mailer-daemon@googlemail.com>",
        subject="Delivery Status Notification (Failure)",
        text=(
            "Address not found\n\n"
            "Your message wasn't delivered to priya@acme.com because the address couldn't "
            "be found.\n"
            "550 5.1.1 The email account that you tried to reach does not exist."
        ),
        headers=AUTO_REPLIED,
    )
    arrive(fake_google, clock, account, bounce)
    until(lambda: len(_cards(rpc)) == 1)
    until(lambda: _pending_observations() == 0)

    cards = _cards(rpc)
    assert len(cards) == 1
    card = cards[0]
    assert card["urgency"] == "now"
    assert card["task"]["status"] == "completed"
    assert card["disposition"] == {"kind": "active"}
    assert card["needs_you"] is False
    assert card["status_card"] is False
    assert card["origin"]["kind"] == "follow"
    assert card["origin"]["id"].startswith("champion_departure:priya@acme.com:")
    assert card["about"]["item"]["app"] == "Gmail"
    assert "Priya Shah" in card["communication"]
    assert "Acme Enterprise" in card["communication"]
    assert card["your_move"]
    assert len(decision_model.states) == asked_before
    assert len(fake_openai.requests) == calls_before
    assert outcome(bounce.subject) == "woke"


def test_departure_auto_reply_bypasses_auto_reply_stop_and_includes_replacement(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    _seed_acme_champion()
    asked_before = len(decision_model.states)

    departure = Mail(
        "acme-departure",
        sender="Priya Shah <priya@acme.com>",
        subject="Automatic reply: Acme Enterprise rollout",
        text=(
            "Thank you for your note. I am no longer with Acme Corp.\n"
            "Please contact Sarah Chen (sarah@acme.com) going forward for the Enterprise rollout."
        ),
        headers=AUTO_REPLIED,
    )
    arrive(fake_google, clock, account, departure)
    until(lambda: len(_cards(rpc)) == 1)
    until(lambda: _pending_observations() == 0)

    card = _cards(rpc)[0]
    assert card["urgency"] == "now"
    assert card["task"]["status"] == "completed"
    assert card["disposition"] == {"kind": "active"}
    assert card["about"]["item"]["app"] == "Gmail"
    assert "Sarah Chen" in card["communication"]
    assert "sarah@acme.com" in card["communication"]
    assert "Sarah Chen" in card["your_move"]
    assert len(decision_model.states) == asked_before
    assert outcome(departure.subject) == "woke"


def test_ordinary_ooo_stays_suppressed_and_second_bounce_does_not_duplicate_or_loop(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    _seed_acme_champion()
    asked_before = len(decision_model.states)

    ooo = Mail(
        "acme-ooo",
        sender="Priya Shah <priya@acme.com>",
        subject="Automatic reply: Q1 check-in",
        text="I am out of office until Monday, returning Jan 12 with limited access to email.",
        headers=AUTO_REPLIED,
    )
    arrive(fake_google, clock, account, ooo)
    decided(decision_model, asked_before + 1)
    until(lambda: _pending_observations() == 0)
    assert _cards(rpc) == []
    assert outcome(ooo.subject).startswith("The Decision model found nothing to wake for")

    first_bounce = Mail(
        "acme-bounce-a",
        sender="Mail Delivery Subsystem <mailer-daemon@googlemail.com>",
        subject="Delivery Status Notification (Failure)",
        text="550 5.1.1 Address not found: priya@acme.com does not exist.",
        headers=AUTO_REPLIED,
    )
    second_bounce = Mail(
        "acme-bounce-b",
        sender="postmaster@acme.com",
        subject="Undeliverable: Follow-up on contract",
        text="Final-Recipient: rfc822; priya@acme.com\n550 5.1.10 Recipient not found.",
    )
    arrive(fake_google, clock, account, first_bounce)
    until(lambda: len(_cards(rpc)) == 1)
    until(lambda: _pending_observations() == 0)
    handled_after_first = _handled_mail_count()

    arrive(fake_google, clock, account, second_bounce)
    until(lambda: _handled_mail_count() == handled_after_first + 1)
    until(lambda: _pending_observations() == 0)

    cards = _cards(rpc)
    assert len(cards) == 1
    assert cards[0]["urgency"] == "now"
