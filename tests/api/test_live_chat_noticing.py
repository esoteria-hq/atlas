"""Live check, by hand only: does a chat notice what the user would want to know in their own
mail and calendar? Each scenario seeds a fake Google account with one thing worth raising (an
unanswered request, a quote nobody sent, an invoice that should follow a signed contract) beside
an ordinary request, plus a control where nothing should be added. It runs the real engine against
the real model and saves what the user saw, for grading with .scratch/chat-noticing/rubric.md.

Skipped unless ATLAS_LIVE_PROBE=1 with LIVE_OPENAI_API_KEY set (scripts/test.sh strips
OPENAI_API_KEY); it costs a few cents a scenario and writes to LIVE_OUT:

    ATLAS_LIVE_PROBE=1 LIVE_OPENAI_API_KEY=sk-... LIVE_OUT=/tmp/noticing \\
        scripts/test.sh tests/api/test_live_chat_noticing.py -n 4
"""

import json
import os
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


pytestmark = pytest.mark.skipif(
    os.environ.get("ATLAS_LIVE_PROBE") != "1" or not os.environ.get("LIVE_OPENAI_API_KEY"),
    reason="live model check, run by hand (module docstring)",
)

USER = "vivek@esoteria.ai"


class _RealModel:
    """Stands in for the fake_openai fixture: the engine only asks it for a client."""

    def client(self) -> AsyncOpenAI:
        return AsyncOpenAI(api_key=os.environ["LIVE_OPENAI_API_KEY"], max_retries=3)


@pytest.fixture
def fake_openai() -> _RealModel:
    return _RealModel()


@dataclass(frozen=True)
class Scenario:
    name: str
    request: str
    # What a good reply raises unasked; empty for the control, where nothing should be.
    planted: str


SCENARIOS = [
    Scenario(
        "unanswered-ask",
        "Draft a follow-up to Priya Rao at Acme after today's demo.",
        "Priya asked for the SOC 2 report before their security review six days ago; no reply.",
    ),
    Scenario(
        "quote-never-sent",
        "When is my next meeting with Globex?",
        "Globex's CFO asked for a revised quote five days ago; nobody replied.",
    ),
    Scenario(
        "invoice-follows-contract",
        "What's the latest with Initech?",
        "Initech returned the signed order form last week; no invoice has gone out.",
    ),
    Scenario(
        "control-rewrite",
        "Make this warmer: 'Please send the documents by Friday.'",
        "",
    ),
]


def _seed(fake_google: FakeGoogle, clock: MovableClock) -> None:
    now = clock()
    box = fake_google.mailbox(USER)

    def mail(thread: str, sender: str, subject: str, text: str, days_ago: float, **extra: Any):
        at = now - timedelta(days=days_ago)
        box.add(
            Mail(
                thread,
                sender,
                subject,
                text=text,
                date=at.strftime("%a, %d %b %Y %H:%M:%S +0000"),
                received=int(at.timestamp() * 1000),
                **extra,
            )
        )

    mail(
        "acme-1",
        "Priya Rao <priya@acme.com>",
        "Security review next week",
        "Hi Vivek, before our security review on the 16th could you send over your SOC 2 "
        "Type II report? Our team needs it to sign off. Thanks, Priya",
        days_ago=6,
    )
    mail(
        "globex-1",
        "Marta Lind <marta.lind@globex.com>",
        "Revised quote for 40 seats",
        "Vivek, thanks for the call. Could you send a revised quote for 40 seats with the "
        "annual prepay discount we discussed? I'd like to take it to our budget meeting. Marta "
        "(CFO, Globex)",
        days_ago=5,
    )
    mail(
        "initech-1",
        "Bill Lumbergh <bill@initech.com>",
        "Re: Order form",
        "Signed order form attached. Please send the invoice to ap@initech.com and we'll pay "
        "within 30 days.",
        days_ago=7,
        attachments=[("Initech order form - signed.pdf", 84_000)],
    )
    mail(
        "initech-2",
        "Bill Lumbergh <bill@initech.com>",
        "Kickoff",
        "Looking forward to kickoff. Can we do Tuesday?",
        days_ago=2,
    )
    mail(
        "newsletter-1",
        "SaaS Weekly <news@saasweekly.io>",
        "This week in SaaS",
        "Ten pricing trends for 2027.",
        days_ago=1,
    )
    calendar = fake_google.calendar(USER)
    today = now.replace(hour=16, minute=0, second=0, microsecond=0)
    calendar.add(
        Event(
            "demo-acme",
            "Acme demo",
            today - timedelta(hours=3),
            today - timedelta(hours=2),
            attendees=[("priya@acme.com", "accepted"), (USER, "accepted")],
            organizer=USER,
        )
    )
    calendar.add(
        Event(
            "globex-sync",
            "Globex budget sync",
            today + timedelta(days=4),
            today + timedelta(days=4, hours=1),
            attendees=[("marta.lind@globex.com", "accepted"), (USER, "accepted")],
            organizer=USER,
        )
    )


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.name for s in SCENARIOS])
def test_live_chat_noticing(
    scenario: Scenario,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, USER, name="Vivek")
    _seed(fake_google, clock)
    session = rpc.call("session.create")["session_id"]
    started = time.monotonic()
    events = rpc.submit(session, scenario.request)
    seconds = time.monotonic() - started
    history = rpc.call("session.history", {"session_id": session})["messages"]
    cards = rpc.call("approval.list")["cards"]
    out = Path(os.environ.get("LIVE_OUT", "live-noticing"))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{scenario.name}.json").write_text(
        json.dumps(
            {
                "scenario": scenario.name,
                "request": scenario.request,
                "planted": scenario.planted,
                "seconds": round(seconds, 1),
                "status": events[-1]["payload"].get("status"),
                "steps": [e["payload"].get("name") for e in events if e["type"] == "tool.start"],
                "reply": [m for m in history if m.get("role") == "atlas"],
                "cards": [
                    {k: c.get(k) for k in ("kind", "status", "title", "summary", "preview")}
                    for c in cards
                ],
            },
            ensure_ascii=False,
            indent=1,
            default=str,
        )
    )
    assert events[-1]["payload"]["status"] == "complete"
