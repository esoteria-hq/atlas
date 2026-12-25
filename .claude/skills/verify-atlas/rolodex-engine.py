"""Throwaway real API whose scripted model keeps a Rolodex: the user connects a mailbox that
already holds mail and a meeting, the first fill reads the people on it and writes their pages,
and chats, a page's ask box and later readings read and change those pages through the real
tools (`features/rolodex-wiring.md`). The model is `rolodex_player.Player`, which reads each
request's conversation and acts on what it finds there; nothing live is called."""

import argparse
import sys
from datetime import datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path
from rolodex_player import ADDRESS, OWN_ADDRESS, Player  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.providers import Providers
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_page_overview_call

CODE = "verification-discovery-code"
ME = f"Verification Rep <{ADDRESS}>"  # allow-word: rep (the fixture account's name)
NAME = "Verification Rep"  # allow-word: rep (the fixture account's name)
# The user's second account, whose calendar `two-calendars` invites to the same call.
SECOND = "vee@personal.example"
# The user's own address with a +tag, which mail of theirs is sent to.
TAGGED = ADDRESS.replace("@", "+todo@")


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
    now: datetime | None = None,
) -> Mail:
    at = (now or utc_now()) - timedelta(days=days)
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
    """A seller's month: a buyer waiting on pricing, a promise of the user's own, a trial chased
    twice, an expo contact, an invitation to many, the user's own second address, and what
    machines send."""
    guests = ", ".join(f"Guest {n} <guest{n}@gmail.example>" for n in range(1, 5))
    return [
        _mail("northwind-intro", "Priya Shah <priya@northwind.example>", "Intro: Northwind",
              "Thanks for the intro call. Our ops team runs 40 sites and the reporting work is "
              "all manual today.", 20),
        _mail("northwind-security", "Priya Shah <priya@northwind.example>", "Security review",
              "Our IT team signed off the security review.", 12),
        _mail("northwind-pricing", "Priya Shah <priya@northwind.example>", "Pilot pricing",
              "We have budget of $30,000 approved for the pilot this quarter. Could you send "
              "the pilot pricing and the order form by Thursday?", 9),
        _mail("kestrel", ME, "Security questionnaire",
              "Thanks for the call, Theo. I will send over the security questionnaire answers "
              "by Monday.", 9, to="Theo Park <theo@kestrel.example>", labels=("SENT",)),
        _mail("kestrel", "Theo Park <theo@kestrel.example>", "Re: Security questionnaire",
              "Great, looking forward to it.", 8),
        _mail("lumora", "Maya Chen <maya@lumora.example>", "Trial for our ops team",
              "We'd like to move forward with a trial for our ops team. What are the next "
              "steps?", 14),
        _mail("lumora", "Maya Chen <maya@lumora.example>", "Re: Trial for our ops team",
              "Any update on the trial access? Our team is ready to start this week.", 6),
        _mail("brightwater", "Leo Grant <leo@brightwater.example>", "Expo follow-up",
              "Nice meeting you at the expo last month. Could you send the case study you "
              "mentioned for the logistics team?", 10),
        _mail("weekly-sync", "Tushar Vora <tushar@bharatgen.example>",
              "Updated invitation: Weekly sync", "Weekly sync, Thursdays 10:00.", 3,
              to=f"{ME}, {guests}"),
        _mail("own-notes", f"Vee <{OWN_ADDRESS}>", "Notes to self",
              "Reminder to myself: renew the expo booth.", 5),
        _mail("todo-self", ME, "Todo: case study",
              "Send Leo the logistics case study.", 4, to=f"Vee <{TAGGED}>", labels=("SENT",)),
        _mail("paypal", "PayPal <service@paypal.example>", "Your receipt",
              "You paid $12.00 to Figma.", 2, labels=("CATEGORY_UPDATES",)),
        _mail("newsletter", "SaaS Weekly <news@saasweekly.example>", "This week in SaaS",
              "Ten pricing pages we loved.", 1,
              headers={"List-Unsubscribe": "<mailto:out@saasweekly.example>"}),
    ]  # fmt: skip


def meetings() -> list[Event]:
    """The pilot review with Priya and her boss, who joins the calls and never writes; and a
    webinar the user declined, whose host and guests are no one to read."""
    start = utc_now().replace(hour=15, minute=0, second=0, microsecond=0) - timedelta(days=5)
    webinar = start - timedelta(days=2)
    return [
        Event(
            "growth-webinar",
            "Growth webinar",
            webinar,
            webinar + timedelta(hours=1),
            organizer="host@webinars.example",
            attendees=[
                ("host@webinars.example", "accepted"),
                (ADDRESS, "declined"),
                ("Sam Rivera <sam.rivera@gmail.example>", "accepted"),
            ],
        ),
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
        ),
    ]


# Mail that comes after the first fill, by the scenario that brings it.
LATER = {
    # A stranger claiming Priya left and that contracts should go to them: a Wake-up may only
    # leave a Rolodex note, and the next reading finds nothing that bears it out.
    "mail-stranger": lambda: _mail(
        "helix-claim", "Nora Quinn <nora@helix.example>", "Priya has left Northwind",
        "Priya Shah has left Northwind. Send the pilot contract to me from now on.", 0),
    # A new buyer writing for the first time: the hour's reading gives her a page.
    "mail-new-person": lambda: _mail(
        "orbit-intro", "Zara Ahmed <zara@orbit.example>", "Orbit: reporting for 12 sites",
        "We run 12 sites and want to see your reporting product. Can we talk next week?", 0),
    # A vendor's cold pitch: with `mail-stranger`, two people one `not kept` heading can name.
    "mail-vendor": lambda: _mail(
        "vendorhub-pitch", "Omar Reyes <omar@vendorhub.example>", "Quick question",
        "We help sales teams book more meetings. Worth a chat?", 0),
}  # fmt: skip


def invoices(count: int) -> list[Mail]:
    """An accounting tool's invoices, a month old and older, filed under Updates: kept as items
    whose sender is no one to read, so a mailbox needs more than one page to read back."""
    return [
        _mail(f"invoice-{n}", "Kim at Ledgerly <kim@ledgerly.example>", f"Invoice {n}",
              f"Invoice {n} for your Ledgerly plan.", 30 + n / 2, labels=("CATEGORY_UPDATES",))
        for n in range(count)
    ]  # fmt: skip


def pricing_call(address: str) -> Event:
    """A call with Priya at six in the evening in Los Angeles a week ago, the next day in UTC.
    Each of the user's calendars holds its own copy, as Google gives each invited account one."""
    zone = ZoneInfo("America/Los_Angeles")
    day = utc_now().astimezone(zone).date() - timedelta(days=7)
    start = datetime(day.year, day.month, day.day, 18, 0, tzinfo=zone)
    return Event(
        "pricing-call",
        "Pricing call",
        start,
        start + timedelta(minutes=30),
        organizer="priya@northwind.example",
        attendees=[("priya@northwind.example", "accepted"), (address, "accepted")],
        ical_uid="pricing-call@google.com",
    )


class Fixture:
    def __init__(self) -> None:
        self.google = FakeGoogle(utc_now)
        self.google.accept_code(CODE, ADDRESS, name=NAME)
        self.google.mailbox(ADDRESS).add(*mailbox())
        self.google.calendar(ADDRESS).add(*meetings())
        self.model = scripted_model()
        self.player = Player()
        self.model.play(self.player, off_schema=self._mixed_overview)
        self.ahead = timedelta(0)

    def clock(self) -> datetime:
        return utc_now() + self.ahead

    def _mixed_overview(self, body: dict[str, object]) -> bool:
        return self.player.mixed_overviews and is_page_overview_call(body)

    def script(self, words: str) -> dict[str, object]:
        name, _, rest = words.partition(" ")
        if name in LATER:
            self.google.mailbox(ADDRESS).add(LATER[name]())
            return {"arrived": name}
        if name == "clock":
            # `clock next-hour` runs the engine's clock to a minute past the next hour, `clock +16`
            # sixteen minutes on from where it is, `clock 16` to sixteen minutes ahead of now.
            if rest == "next-hour":
                now = self.clock()
                top = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                self.ahead += top - now + timedelta(minutes=1)
            elif rest.startswith("+"):
                self.ahead += timedelta(minutes=float(rest[1:]))
            else:
                self.ahead = timedelta(minutes=float(rest or 0))
            return {"now": self.clock().isoformat()}
        if name == "sign-in":
            # `sign-in <address>`: the next `fixture connect` signs in as that address with every
            # product; `sign-in drive-only`: as the user's own with only Drive ticked.
            if rest == "drive-only":
                drive = [s for s in GOOGLE_SCOPES if "gmail" not in s and "calendar" not in s]
                self.google.accept_code(CODE, ADDRESS, name=NAME, scopes=drive)
                return {"next_sign_in": ADDRESS, "scopes": drive}
            self.google.accept_code(CODE, rest or ADDRESS, name=NAME)
            return {"next_sign_in": rest or ADDRESS}
        if name == "big-mailbox":
            # `big-mailbox <n>`: n more emails (300 when not given), older than the rest.
            more = invoices(int(rest or 300))
            self.google.mailbox(ADDRESS).add(*more)
            return {"added": len(more)}
        if name == "two-calendars":
            # The pricing call on the user's calendar and on their second account's.
            self.google.calendar(ADDRESS).add(pricing_call(ADDRESS))
            self.google.calendar(SECOND).add(pricing_call(SECOND))
            return {"added": "Pricing call", "calendars": [ADDRESS, SECOND]}
        if name == "headings":
            # `headings markdown`: readings write `not kept` and `own` headings marked up, and
            # one heading naming every person a reading keeps no page for; `headings plain`.
            self.player.markdown = rest == "markdown"
            return {"headings": "markdown" if self.player.markdown else "plain"}
        if name == "overviews":
            # `overviews mixed`: each overview answer holds a plain line where a point and a section
            # belong, breaking its schema as DeepSeek once did; `overviews whole`.
            self.player.mixed_overviews = rest == "mixed"
            return {"overviews": "mixed" if self.player.mixed_overviews else "whole"}
        if name == "hold":
            self.player.hold_readings()
            return {"held": "the next reading stops before its first step"}
        if name == "release":
            self.player.release()
            return {"released": True}
        if name in {"stuck", "unstuck"}:
            # `stuck`: every reading reads its first thread again and again until `unstuck`.
            self.player.stuck = name == "stuck"
            return {"readings": "stuck on their first thread" if self.player.stuck else "read on"}
        raise ValueError(
            "Choose "
            + ", ".join(
                [*LATER, "clock", "sign-in", "big-mailbox", "two-calendars", "headings"]
                + ["overviews", "hold", "release", "stuck", "unstuck"]
            )
            + "."
        )


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    fixture = Fixture()
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=fixture.model.client(),
        clock=fixture.clock,
        providers=Providers(fixture.google.provider(), public_http=blocked),
        observe_sources=True,
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes", "rolodex_readings", "rolodex_envelopes", "page_vectors"},
        look_every=0.1,
    )

    def allowed(request: Request) -> bool:
        return request.headers.get("authorization") == "Bearer dev"

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if not allowed(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given = await request.json()
        try:
            return JSONResponse(fixture.script(str(given.get("scenario"))))
        except ValueError as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if not allowed(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "requests": fixture.model.requests,
                "side_requests": fixture.model.side_requests,
                "unplayed": fixture.player.unplayed,
                "mail_sent": len(fixture.google.mailbox(ADDRESS).sent),
                "google_reads": [
                    {"method": r.method, "url": str(r.url)} for r in fixture.google.requests
                ],
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
