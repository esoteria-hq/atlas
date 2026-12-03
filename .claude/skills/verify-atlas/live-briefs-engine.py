"""The configured model's live judgment of a repeating meeting's briefs over a synthetic Google
account and a clock the driver moves: a daily catch-up with Sasha on three days running, a first
call with Priya at Acme (outside the user's company) three hours before day 1's catch-up, mail
from Sasha only when `news` says so, and a stand-in transcriber for a recording. No real provider
is reached. Scenarios (`$V fixture <words>`): `setup`; `before <day> <minutes>` moves the
engine's clock to that many minutes before day 0, 1 or 2's catch-up (only forward); `news` puts
Sasha's mail about the launch in the inbox at the engine's now; `tentative` puts two Acme invites
the user answered Maybe on the calendar, one at day 2's catch-up and one alone three hours
after it; `reconnect` connects Rowan's Google again after he disconnected it, a new connection
of the same account."""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any, cast

import httpx
import httpx2
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from atlas import config, paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.harness.model_apis import api_of
from atlas.integrations.blitz import Blitz
from atlas.integrations.providers import Providers
from atlas.integrations.route_broker import RouteBroker
from atlas.integrations.tavily import Tavily
from atlas.integrations.tokens import save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.voice.meeting_stt import MeetingTranscript
from evals.proactivity.audit import AuditTransport
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

USER = "rowan@example.com"
SASHA = "sasha@example.com"
PRIYA = "priya@acme.com"
TITLE = "Daily Catch-Up"
# What the stand-in transcriber hears of any recording.
LINES: list[dict[str, Any]] = [
    {"at_sec": 4.0, "speaker": "Speaker 1", "text": "Main went green again this morning."},
    {
        "at_sec": 15.0,
        "speaker": "You",
        "text": "Good. I'll send you the release notes for the launch by tomorrow noon.",
    },
    {"at_sec": 27.0, "speaker": "Speaker 1", "text": "Then we ship on Friday."},
]


class Clock:
    """The engine's time: the real clock moved forward by what the driver asked for."""

    def __init__(self) -> None:
        self.ahead = timedelta()

    def __call__(self) -> datetime:
        return utc_now() + self.ahead

    def move_to(self, moment: datetime) -> None:
        if moment < self():
            raise ValueError(f"The clock is at {self().isoformat()}; it only moves forward.")
        self.ahead = moment - utc_now()


class Transcriber:
    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        return MeetingTranscript(LINES)


class BriefsFixture:
    def __init__(self, key: str, base_url: str) -> None:
        self.audit = AuditTransport(httpx2.AsyncHTTPTransport(), base_url)
        self.key = key
        self.clock = Clock()
        # FakeGoogle only calls its clock here (no scripted Gmail time or quota).
        self.google = FakeGoogle(cast(MovableClock, self.clock))
        # Day 0's catch-up is tomorrow at 17:00 UTC (22:30 in Kolkata), as the live one was.
        tomorrow = (utc_now() + timedelta(days=1)).date()
        self.first = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 17, tzinfo=UTC)

    def start(self, day: int) -> datetime:
        return self.first + timedelta(days=day)

    def scenario(self, words: str) -> dict[str, object]:
        name, *rest = words.split()
        if name == "setup":
            return self._setup()
        if name == "before" and len(rest) == 2:
            day, minutes = int(rest[0]), int(rest[1])
            self.clock.move_to(self.start(day) - timedelta(minutes=minutes))
            return {"now": self.clock().isoformat(), "catch_up": self.start(day).isoformat()}
        if name == "tentative":
            return self._tentative()
        if name == "reconnect":
            return {"google": self._connect()}
        if name == "news":
            now = self.clock()
            self.google.mailbox(USER).add(
                Mail(
                    "launch-moved",
                    f"Sasha <{SASHA}>",
                    "Launch moves to Friday",
                    text=(
                        "Rowan, the partner asked for two more days, so the launch moves to "
                        "Friday. Can you have the release notes ready for tonight's catch-up?"
                    ),
                    to=f"Rowan <{USER}>",
                    date=format_datetime(now),
                    received=int(now.timestamp() * 1000),
                )
            )
            return {"mail": "Launch moves to Friday", "at": now.isoformat()}
        raise ValueError("Choose setup, before <day> <minutes>, news, tentative or reconnect.")

    def _tentative(self) -> dict[str, object]:
        """Two Acme invites the user answered Maybe: at day 2's catch-up, and alone after it."""
        alone = self.start(2) + timedelta(hours=3)
        for event_id, start in (("acme-maybe-1", self.start(2)), ("acme-maybe-2", alone)):
            self.google.calendar(USER).add(
                Event(
                    event_id,
                    "Acme security review",
                    start,
                    start + timedelta(hours=1),
                    attendees=[(USER, "tentative"), (PRIYA, "accepted")],
                    organizer=PRIYA,
                )
            )
        return {"with_catch_up": self.start(2).isoformat(), "alone": alone.isoformat()}

    def _setup(self) -> dict[str, object]:
        """Rowan's Google connected, in Kolkata, with the catch-up on three days running, a first
        call with Priya at Acme three hours before day 1's, and one thread with Sasha from before
        them."""
        now = self.clock()
        config.save_rep_timezone("Asia/Kolkata")
        calendar = self.google.calendar(USER)
        for day in range(3):
            calendar.add(
                Event(
                    f"catch-up-{day}",
                    TITLE,
                    self.start(day),
                    self.start(day) + timedelta(hours=1),
                    attendees=[(USER, "accepted"), (SASHA, "accepted")],
                    organizer=SASHA,
                    meet_link="https://meet.google.com/abc-defg-hij",
                )
            )
        prospect = self.start(1) - timedelta(hours=3)
        calendar.add(
            Event(
                "acme-intro",
                "Acme intro call",
                prospect,
                prospect + timedelta(minutes=45),
                attendees=[(USER, "accepted"), (PRIYA, "accepted")],
                organizer=PRIYA,
                description="Priya wants to see how Atlas handles their renewal pipeline.",
            )
        )
        earlier = now - timedelta(hours=3)
        self.google.mailbox(USER).add(
            Mail(
                "launch-plan",
                f"Sasha <{SASHA}>",
                "Launch plan",
                text="The launch stays on Wednesday. Main needs to be green before then.",
                to=f"Rowan <{USER}>",
                date=format_datetime(earlier),
                received=int(earlier.timestamp() * 1000),
            )
        )
        return {
            "google": self._connect(),
            "catch_ups": [self.start(day).isoformat() for day in range(3)],
            "acme_intro": prospect.isoformat(),
        }

    def _connect(self) -> str:
        """Rowan's Google signed in and connected, as Connectors' Connect does; its connection's
        id, a new one when he disconnected it."""
        tokens = self.google.signed_in(USER)
        with closing(connect()) as database:
            google = save_connection(
                database,
                provider="google",
                address=USER,
                name="Rowan",
                scopes=tokens.scopes,
                now=self.clock().timestamp(),
            )
        save_tokens(google.id, tokens)
        return google.id

    def evidence(self) -> dict[str, object]:
        with closing(connect()) as database:
            briefs = database.execute(
                "SELECT b.kind, b.occurrence, b.starts_at, b.title, b.created_at, length(b.body),"
                " c.decision, c.reason FROM briefs b LEFT JOIN coordinator_reports c"
                " ON c.task_id = b.task_id ORDER BY b.created_at"
            ).fetchall()
        return {
            "model_kind": "live model; synthetic providers",
            "model": config.language_model().model,
            "engine_now": self.clock().isoformat(),
            "briefs": [
                dict(
                    zip(
                        (
                            "kind",
                            "occurrence",
                            "starts_at",
                            "title",
                            "created_at",
                            "characters",
                            "coordinator",
                            "reason",
                        ),
                        row,
                        strict=True,
                    )
                )
                for row in briefs
            ],
            "model_requests": len(self.audit.records),
        }


def application(fixture: BriefsFixture) -> FastAPI:
    blocked = httpx.MockTransport(
        lambda request: httpx.Response(503, json={"error": "No synthetic public source."})
    )
    app = create_app(
        openai=fixture.audit.client(fixture.key),
        clock=fixture.clock,
        providers=Providers(
            fixture.google.provider(), public_http=httpx.AsyncClient(transport=blocked)
        ),
        web=Tavily("verification-unavailable", transport=blocked),
        blitz=Blitz("verification-unavailable", transport=blocked),
        route_broker=RouteBroker(paths.atlas_home() / "no-server-route-broker.sock"),
        meeting_transcriber=Transcriber(),
        learn_your_voice=False,
        rolodex_check_every=3600.0,
    )

    def allowed(request: Request) -> bool:
        return request.headers.get("authorization") == "Bearer dev"

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if not allowed(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        try:
            return JSONResponse(fixture.scenario(str((await request.json())["scenario"])))
        except (ValueError, KeyError) as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if not allowed(request):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(json.loads(json.dumps(fixture.evidence(), default=str)))

    return app


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    verify_root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("Live acceptance requires a driver-owned .verify/<run>/home profile.")
    api = api_of(config.language_model().model)
    key = os.environ.get(api.key_name)
    if not key:
        raise ValueError(f"Live acceptance requires {api.key_name}.")
    return application(BriefsFixture(key, api.base_url))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
