"""The first look at a newly connected mailbox on the configured model's live judgment: first
discovery and the Rolodex's first fill over the live-productivity fixture's synthetic Google,
its mailbox filled before the user connects it (`features/first-look.md`)."""

import importlib
import os
import sys
from datetime import timedelta
from email.utils import format_datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas import config, paths
from atlas.harness.agent import utc_now
from atlas.harness.model_apis import api_of
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

_live = importlib.import_module("live-productivity-engine")
ADDRESS = _live.ADDRESS

# Hard-wrapped plain text, as mail clients send it: a quote across a line break is one sentence.
_PRICING = (
    "Hi,\n\nWe have budget approved for the pilot this quarter. Could you send\n"
    "the pilot pricing and the order form by Thursday so we can get it\n"
    "signed before our board meeting?\n\nThanks,\nPriya"
)
_SAM = (
    "Heads up: Priya at Northwind asked for the pilot pricing and order\n"
    "form last week and I don't think anyone answered her yet. Can you\n"
    "pick it up? It's in her own thread with you.\n\nSam"
)


def _mail(
    thread: str,
    sender: str,
    subject: str,
    text: str,
    days: float,
    *,
    to: str = ADDRESS,
    labels: tuple[str, ...] = (),
    headers: dict[str, str] | None = None,
) -> Mail:
    at = utc_now() - timedelta(days=days)
    return Mail(
        thread,
        sender,
        subject,
        text=text,
        to=to,
        date=format_datetime(at),
        received=int(at.timestamp() * 1000),
        labels=labels,
        headers=headers or {},
    )


def mailbox() -> list[Mail]:
    """A month of a seller's mail: three buyers waiting on them in different ways, a colleague
    pointing at one of them, a request later put in the bin, a prospect the user wrote to whose
    reply came through their CRM (filed under Updates), and what machines and other people's
    invitations bring."""
    me = f"Verification Rep <{ADDRESS}>"  # allow-word: rep (the fixture account's name)
    guests = ", ".join(f"Guest {n} <guest{n}@gmail.example>" for n in range(1, 7))
    return [
        _mail("northwind-intro", "Priya Shah <priya@northwind.example>", "Intro: Northwind",
              "Thanks for the intro call. Our ops team runs 40 sites and the\n"
              "reporting work is all manual today.", 20),
        _mail("northwind-security", "Priya Shah <priya@northwind.example>",
              "Security review", "Our IT team signed off the security review.", 12),
        _mail("northwind-pricing", "Priya Shah <priya@northwind.example>", "Pilot pricing",
              _PRICING, 9),
        _mail("sam-fyi", "Sam Lee <sam@verification.example>", "Northwind pricing", _SAM, 4),
        _mail("kestrel", me, "Security questionnaire",
              "Thanks for the call, Theo. I will send over the security\n"
              "questionnaire answers by Monday.", 9, to="Theo Park <theo@kestrel.example>",
              labels=("SENT",)),
        _mail("kestrel", "Theo Park <theo@kestrel.example>", "Re: Security questionnaire",
              "Great, looking forward to it.", 8),
        _mail("lumora", "Maya Chen <maya@lumora.example>", "Trial for our ops team",
              "We'd like to move forward with a trial for our ops team. What\n"
              "are the next steps?", 14),
        _mail("lumora", "Maya Chen <maya@lumora.example>", "Re: Trial for our ops team",
              "Any update on the trial access? Our team is ready to start\n"
              "this week.", 6),
        _mail("brightwater", "Leo Grant <leo@brightwater.example>", "Expo follow-up",
              "Nice meeting you at the expo last month.", 10),
        _mail("brightwater", "Leo Grant <leo@brightwater.example>", "Re: Expo follow-up",
              "Could you send the case study you mentioned for the logistics\n"
              "team?", 7, labels=("TRASH",)),
        _mail("weekly-sync", "Tushar Vora <tushar@bharatgen.example>",
              "Updated invitation: Weekly sync", "Weekly sync, Thursdays 10:00.", 3,
              to=f"{me}, {guests}"),
        _mail("helix-intro", me, "Deck from today", "Great meeting you, Arjun. Here is the deck "
              "we went through.", 16, to="Arjun Rao <arjun@helix.example>", labels=("SENT",)),
        _mail("helix-sequence", "Arjun Rao <arjun@helix.example>", "Helix: next steps",
              "Thanks for the deck. Before we go further, could you share your\n"
              "SOC 2 report with our security lead?", 5, labels=("CATEGORY_UPDATES",)),
        _mail("paypal", "PayPal <service@paypal.example>", "Your receipt",
              "You paid $12.00 to Figma.", 2, labels=("CATEGORY_UPDATES",)),
        _mail("newsletter", "SaaS Weekly <news@saasweekly.example>", "This week in SaaS",
              "Ten pricing pages we loved.", 1,
              headers={"List-Unsubscribe": "<mailto:out@saasweekly.example>"}),
        # A long history with Priya: a reading may write her page before reading all of it.
        *(
            _mail(f"northwind-weekly-{n}", "Priya Shah <priya@northwind.example>",
                  f"Weekly check-in {n}", f"Notes from check-in {n}: rollout on track at\n"
                  f"site {n}; no blockers.", 15 + n)
            for n in range(1, 13)
        ),
    ]  # fmt: skip


def meetings() -> list[Event]:
    """The pilot review with Priya and her boss, who joins the calls and never writes."""
    start = utc_now().replace(hour=15, minute=0, second=0, microsecond=0) - timedelta(days=5)
    return [
        Event(
            "northwind-review",
            "Northwind pilot review",
            start,
            start + timedelta(minutes=45),
            attendees=[
                (ADDRESS, "accepted"),
                ("priya@northwind.example", "accepted"),
                ("rahul@northwind.example", "accepted"),
            ],
            description="Rahul Mehta (COO, Northwind) signs off the pilot budget.",
        )
    ]


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    verify_root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("Live acceptance requires a driver-owned .verify/<run>/home profile.")
    api = api_of(config.language_model().model)
    key = os.environ.get(api.key_name)
    if not key:
        raise ValueError(f"Live acceptance requires {api.key_name}.")
    _live.write_ups_only()
    fixture = _live.LiveFixture(key, base_url=api.base_url)
    fixture.google.mailbox(ADDRESS).add(*mailbox())
    fixture.google.calendar(ADDRESS).add(*meetings())
    return _live.application(
        fixture,
        discover_mail=True,
        own_work={"page_changes", "rolodex_readings", "rolodex_envelopes"},
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
