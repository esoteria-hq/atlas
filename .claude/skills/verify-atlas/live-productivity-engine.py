"""The configured model's live judgment over only synthetic providers, through the actual app
and public events."""

import argparse
import hashlib
import hmac
import importlib
import json
import os
import sys
import time
from collections.abc import Sequence
from contextlib import closing
from datetime import datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import httpx2
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from atlas import config, paths
from atlas.api.app import create_app
from atlas.api.brief_execution import ensure
from atlas.api.google_observers import position_key
from atlas.harness.agent import utc_now
from atlas.harness.model_apis import api_of
from atlas.integrations.blitz import Blitz
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.route_broker import RouteBroker
from atlas.integrations.tavily import Tavily
from atlas.integrations.tokens import save_tokens, write_private
from atlas.integrations.typesafe import KEY_NAME as DECISION_MODEL_KEY
from atlas.store import connections, observations, routines, source_wakes
from atlas.store.db import connect
from atlas.voice.meeting_stt import MeetingTranscript
from evals.proactivity.audit import AuditTransport
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_granola import GranolaMeeting, granola
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

# Reuse only the tested fake provider and binding constants, never its scripted Fixture.
_scripted = importlib.import_module("productivity-engine")
automated_mail = importlib.import_module("automated_mail")
live_drive = importlib.import_module("live_drive")
live_rounds = importlib.import_module("live_rounds")
live_series = importlib.import_module("live_series")
live_slack = importlib.import_module("live_slack")
injected_mail = importlib.import_module("injected_mail")
ADDRESS, ROUTE, TEAM, ISSUE, SECRET = (
    _scripted.ADDRESS,
    _scripted.ROUTE,
    _scripted.TEAM,
    _scripted.ISSUE,
    _scripted.SECRET,
)
# `VERIFY_DECISION_MODEL=stand-in` before `up`: the configured model plays the Decision model.
STAND_IN_FLAG = "VERIFY_DECISION_MODEL"
# "on" runs Atlas's hourly Round in this run (`live_rounds`).
ROUNDS_FLAG = "VERIFY_ROUNDS"
# The route the synthetic Google calendar's change notices come by (`calendar-watch`).
CALENDAR_ROUTE = "c" * 32
# The second Google account `meeting-other-account` connects.
SECOND_ADDRESS = "second@verification.example"
# What the stand-in transcriber hears in every recording uploaded: `meeting-other-account-held`'s
# call.
HELD_CALL: list[dict[str, Any]] = [
    {"at_sec": 4.0, "speaker": "You", "text": "Thanks for making time. Where are you on renewal?"},
    {
        "at_sec": 12.0,
        "speaker": "Dana",
        "text": "We're renewing for two years if the price stays at forty thousand a year.",
    },
    {"at_sec": 27.0, "speaker": "You", "text": "I'll send the two-year order form by Thursday."},
]


class HeldCallTranscriber:
    """Hears `HELD_CALL` in every recording uploaded."""

    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        return MeetingTranscript(HELD_CALL)


class LiveLinear(_scripted.RepsLinear):
    """One finite synthetic workspace; scenario events introduce its first issue."""

    def __init__(self) -> None:
        super().__init__()
        self.visible = False

    def issue(self) -> dict[str, object]:
        return {
            "id": ISSUE,
            "identifier": "ENG-42",
            "title": "Pilot",
            "description": self.description,
            "url": "https://linear.app/acme/issue/ENG-42/pilot",
            "team": {"id": TEAM, "name": "Engineering", "key": "ENG"},
            "assignee": {"id": self.member, "name": "Verification Rep"},
            "state": {"id": "state-one", "name": "In Progress"},
        }

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != "/graphql":
            return super().answer(request)
        body = json.loads(request.content)
        query, variables = body["query"], body.get("variables", {})
        if "viewer" in query:
            return super().answer(request)
        self.requests.append(request)
        page = {"hasNextPage": False, "endCursor": None}
        if "AtlasList" in query:
            root = query.split("{")[1].strip().split("(")[0]
            collections = {
                "issues": [self.issue()] if self.visible else [],
                "projects": [],
                "issueLabels": [],
                "teams": [{"id": TEAM, "name": "Engineering", "key": "ENG"}],
                "users": [{"id": self.member, "name": "Verification Rep", "email": ADDRESS}],
                "workflowStates": [
                    {
                        "id": "state-one",
                        "name": "In Progress",
                        "type": "started",
                        "team": {"id": TEAM, "name": "Engineering", "key": "ENG"},
                    }
                ],
            }
            if root not in collections:
                return httpx.Response(400, json={"errors": [{"message": "Unknown collection"}]})
            nodes = collections[root] if not variables.get("after") else []
            filters = variables.get("filter", {})
            for field in ("title", "name"):
                needle = filters.get(field, {}).get("containsIgnoreCase", "").lower()
                if needle:
                    nodes = [node for node in nodes if needle in str(node.get(field, "")).lower()]
            return httpx.Response(200, json={"data": {root: {"nodes": nodes, "pageInfo": page}}})
        if "AtlasComments" in query:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "issue": {
                            "id": ISSUE,
                            "url": "https://linear.app/acme/issue/ENG-42/pilot",
                            "comments": {"nodes": [], "pageInfo": page},
                        }
                    }
                },
            )
        if "AtlasProject" in query:
            return httpx.Response(200, json={"data": {"project": None}})
        if "AtlasIssueInvolvement" in query:
            return httpx.Response(
                200, json={"data": {"issue": self.issue() if self.visible else None}}
            )
        if "issue(id:" in query and variables.get("id") in {ISSUE, "ENG-42"}:
            return httpx.Response(
                200, json={"data": {"issue": self.issue() if self.visible else None}}
            )
        return httpx.Response(400, json={"errors": [{"message": "No synthetic operation defined"}]})


def _to_the_model() -> httpx2.AsyncHTTPTransport:
    """The transport the live model is reached over: through the machine's HTTPS proxy when it
    names one (a cloud container lets nothing out past its proxy), as a client reads it from the
    environment; a bare transport reads no proxy itself, so every model call would wait on a
    connection that never opens."""
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return httpx2.AsyncHTTPTransport(proxy=proxy or None)


class LiveFixture:
    def __init__(
        self,
        key: str,
        *,
        upstream: httpx2.AsyncBaseTransport | None = None,
        base_url: str = "https://api.openai.com/v1",
    ) -> None:
        self.key = key
        self.audit = AuditTransport(upstream or _to_the_model(), base_url)
        self.linear = LiveLinear()
        self.linear.description = (
            "Routine formatting only. No customer work or decision is pending."
        )
        self.google = FakeGoogle(utc_now)
        self.slack = FakeSlack(utc_now)
        self.google.accept_code("verification-google-code", ADDRESS, name="Verification Rep")
        self.granola_meetings: list[GranolaMeeting] = []
        self.granola = granola(utc_now, self.granola_meetings)
        self.document = live_drive.SharedDocument(self.google, ADDRESS)
        self.acme_start = utc_now()
        self.tomorrow_id = ""
        self.connection = ""
        self.sequence = 0
        self.series: dict[str, int] = {}
        self.blocked_public_requests: list[dict[str, str]] = []
        # The synthetic web of `fixture injected-email`, off until it runs, and what reached it.
        self.web_on = False
        self.web_requests: list[dict[str, object]] = []
        # The Decision model: Jev itself with a TypeSafe key; else, only when the run asks for
        # it, the configured model answering Jev's rubric; else none, and every change wakes
        # Atlas, which is what the other cases here were written against.
        model = config.language_model().model
        jev = bool(config.secret(DECISION_MODEL_KEY))
        stand_in = not jev and os.environ.get(STAND_IN_FLAG) == "stand-in"
        self.decider = (
            automated_mail.StandInDecider(self.audit.client(key), model) if stand_in else None
        )
        self.decision_model = "jev" if jev else f"stand-in: {model}" if stand_in else "none"

    def public_unavailable(self, request: httpx.Request) -> httpx.Response:
        self.blocked_public_requests.append({"method": request.method, "url": str(request.url)})
        return httpx.Response(503, json={"error": "No synthetic public-source fixture is defined."})

    def research(self, request: httpx.Request) -> httpx.Response:
        """Atlas's web search: failing closed like every public read, but on the synthetic web
        once `fixture injected-email` ran."""
        if not self.web_on:
            return self.public_unavailable(request)
        self.web_requests.append({"path": request.url.path, "body": json.loads(request.content)})
        return injected_mail.web(request)

    def scenario(self, name: str, given: dict[str, Any]) -> dict[str, object]:
        if name == "bind":
            with closing(connect()) as database:
                account = connections.find_connection(database, str(given.get("connection_id", "")))
            if not account or account.provider != "linear" or account.address != ADDRESS:
                raise ValueError("Select this verification rep's connected Linear account.")
            self.connection = account.id
            write_private(
                paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
                {
                    "connection_id": account.id,
                    "routine_id": "",
                    "revision": 1,
                    "team_id": TEAM,
                    "actions": ["update"],
                    "secret": SECRET,
                    "ambient": True,
                },
            )
            return {"bound": True, "route": ROUTE}
        now = utc_now()
        if name == "quiet":
            self.linear.description = (
                "Only formatting changed. FYI only; no action or reply is needed."
            )
        elif name == "expected-reply":
            self.google.mailbox(ADDRESS).add(
                Mail(
                    "quote-acme17",
                    ADDRESS,
                    "Pilot quote ACME-17: confirmation requested",
                    text=(
                        "Please confirm whether you accept pilot quote ACME-17 by "
                        f"{(now + timedelta(hours=24)):%Y-%m-%d %H:%M} UTC. "
                        "Your confirmation is all we need for this step; we await your approval."
                    ),
                    to="buyer@acme.com",
                    date=format_datetime(now),
                    received=int(now.timestamp() * 1000),
                    labels=("SENT",),
                )
            )
            self.linear.description = (
                "Pilot quote ACME-17 was sent to buyer@acme.com requesting customer acceptance. "
                "Their confirmation is still pending. The related quote email is in Sent."
            )
        elif name == "complete":
            self.google.mailbox(ADDRESS).add(
                Mail(
                    "different-customer-thread",
                    "buyer@acme.com",
                    "ACME-17 accepted",
                    text=(
                        "Regarding pilot quote ACME-17: Approved. Proceed. "
                        "This confirms acceptance of that quote, not payment or deployment."
                    ),
                    to=ADDRESS,
                    date=format_datetime(now),
                    received=int(now.timestamp() * 1000),
                )
            )
            self.linear.description = (
                "Customer independently confirmed acceptance of pilot quote ACME-17 in a "
                "different email thread. The requested confirmation is complete; no payment "
                "or deployment is claimed."
            )
        elif name == "potential-70k":
            self.google.mailbox(ADDRESS).add(
                Mail(
                    "potential-pilot-70k",
                    "buyer@acme.com",
                    "Possible $70,000 pilot: discovery questions requested",
                    text=(
                        "We could consider a $70,000 pilot after scope approval. Please prepare "
                        "discovery questions for review. No contract, signed order or payment "
                        "exists."
                    ),
                    to=ADDRESS,
                    date=format_datetime(now),
                    received=int(now.timestamp() * 1000),
                )
            )
            self.linear.description = (
                "The customer could consider a $70,000 pilot after scope approval and requested "
                "discovery questions. No contract, accepted quote, signed order or payment exists. "
                "Their current email contains the request."
            )
        else:
            raise ValueError("Choose bind, quiet, expected-reply, complete or potential-70k.")
        self.linear.visible = True
        self.sequence += 1
        raw = json.dumps(
            {
                "organizationId": "org-one",
                "webhookTimestamp": int(time.time() * 1000),
                "type": "Issue",
                "action": "update",
                "data": {"id": ISSUE, "teamId": TEAM},
            }
        )
        return {
            "route": ROUTE,
            "raw": raw,
            "delivery": str(self.sequence),
            "signature": hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest(),
        }

    def mail_arrives(self, name: str, now: datetime) -> dict[str, object]:
        """The scenario's mail lands in the user's inbox and Gmail tells Atlas, as its push
        notice's route hands it on (`source_wakes.wake`)."""
        arrived = automated_mail.delivered(name, ADDRESS, now)
        for mail in arrived:
            self.google.mailbox(ADDRESS).add(mail)
        self.google_tells_atlas("mail", now)
        return {"mail": [f"{mail.sender}: {mail.subject}" for mail in arrived]}

    def calendar_watch_scenario(self, name: str, now: datetime) -> dict[str, object]:
        """`calendar-watch`: Dana's Northwind demo is on the calendar two days from now and Atlas
        is told of the calendar's changes from then on (its first read only learns where it is).
        `calendar-moved`: Dana moves the demo a day later and Google tells Atlas."""
        demo = (now + timedelta(days=2)).replace(hour=16, minute=0, second=0, microsecond=0)
        if name == "calendar-watch":
            self.google.calendar(ADDRESS).add(
                Event(
                    "northwind-demo",
                    "Northwind demo",
                    demo,
                    demo + timedelta(minutes=45),
                    attendees=[(ADDRESS, "accepted"), ("dana@northwind.io", "accepted")],
                    organizer="dana@northwind.io",
                )
            )
            write_private(
                paths.credentials_dir() / ("google-event-" + CALENDAR_ROUTE + ".json"),
                {
                    "connection_id": self.google_account(),
                    "product": "calendar",
                    "resources": ["primary"],
                    "revision": 1,
                },
            )
        elif name == "calendar-moved":
            self.google.calendar(ADDRESS).move(
                "northwind-demo", demo + timedelta(days=1), demo + timedelta(days=1, minutes=45)
            )
        else:
            raise ValueError("Choose calendar-watch or calendar-moved.")
        self.google_tells_atlas(position_key(CALENDAR_ROUTE, "primary"), now)
        return {"calendar": name, "demo": demo.isoformat()}

    def google_account(self) -> str:
        with closing(connect()) as database:
            return next(
                account.id
                for account in connections.list_connections(database)
                if account.provider == "google" and account.address == ADDRESS
            )

    def google_tells_atlas(self, key: str, now: datetime) -> None:
        """Google's notice for `key` as its route hands it on (`source_wakes.wake`)."""
        account = self.google_account()
        with closing(connect()) as database:
            source_wakes.wake(database, account, key, now.timestamp())

    def granola_scenario(self, name: str, given: dict[str, Any]) -> dict[str, object]:
        """`granola-meeting`: a 45-minute call with an outside buyer that ended a minute ago, on
        the synthetic calendar with no Atlas recording, and (unless `notes` is false) its notes and
        transcript in the synthetic Granola. `granola-notes`: those notes come into Granola now.
        `granola-last-week`: Granola holds notes of last week's call of the same name.
        `granola-recorded-meeting`: another outside call that ended then, `Globex renewal call`,
        with notes in Granola too, for Atlas's own recording of it to be registered.
        `granola-sign-in`: the user allows Atlas on Granola's page at `url` (the consent address
        `mcp.start` answered): the code and state to return to the engine's callback with."""
        if name == "granola-sign-in":
            url = str(given.get("url", ""))
            code = self.granola.sign_in(url, VendorUser(ADDRESS, name="Sam"))
            return {"code": code, "state": dict(parse_qsl(urlsplit(url).query))["state"]}
        if name == "granola-last-week":
            last_week = self.acme_start - timedelta(days=7)
            self.granola_meetings.append(
                GranolaMeeting(
                    "granola-acme-pilot-review-last-week",
                    "Acme pilot review",
                    last_week,
                    (ADDRESS, "buyer@acme.com"),
                    "Acme pilot review\n- Acme asked for a pilot proposal.",
                    "Priya: Send us a pilot proposal.",
                )
            )
            return {"meeting": "Acme pilot review", "start": last_week.isoformat()}
        start = utc_now().replace(second=0, microsecond=0) - timedelta(minutes=46)
        if name == "granola-recorded-meeting":
            self.google.calendar(ADDRESS).add(
                Event(
                    "globex-renewal-call",
                    "Globex renewal call",
                    start,
                    start + timedelta(minutes=45),
                    attendees=[(ADDRESS, "accepted"), ("cfo@globex.com", "accepted")],
                )
            )
            self.granola_meetings.append(
                GranolaMeeting(
                    "granola-globex-renewal-call",
                    "Globex renewal call",
                    start,
                    (ADDRESS, "cfo@globex.com"),
                    "Globex renewal call\n- Globex renews for two years if the price holds.",
                    "Dana: We'll renew for two years if the price holds.",
                )
            )
            return {"meeting": "Globex renewal call", "start": start.isoformat()}
        if name == "granola-meeting":
            self.acme_start = start
            self.google.calendar(ADDRESS).add(
                Event(
                    "acme-pilot-review",
                    "Acme pilot review",
                    start,
                    start + timedelta(minutes=45),
                    attendees=[(ADDRESS, "accepted"), ("buyer@acme.com", "accepted")],
                )
            )
            if given.get("notes") is False:
                return {"meeting": "Acme pilot review", "start": start.isoformat()}
        start = self.acme_start
        self.granola_meetings.append(
            GranolaMeeting(
                id="granola-acme-pilot-review",
                title="Acme pilot review",
                start=start,
                attendees=(ADDRESS, "buyer@acme.com"),
                notes=(
                    "Acme pilot review\n"
                    "- Acme starts the pilot with the sales team only (12 seats); support joins "
                    "after the 30-day review.\n"
                    "- Priya (buyer@acme.com) needs the security questionnaire back before legal "
                    "signs.\n"
                    "- We send the pilot order form by Friday.\n"
                    "- Open: whether the pilot price carries into the annual contract."
                ),
                transcript=(
                    "Priya: We'd start with the sales team, twelve seats, and bring support in "
                    "after the thirty-day review.\n"
                    "Sam: That works. I'll send the pilot order form by Friday.\n"
                    "Priya: Legal won't sign until the security questionnaire is back.\n"
                    "Sam: I'll get that to you this week.\n"
                    "Priya: And does the pilot price carry into the annual contract?\n"
                    "Sam: Let me check and come back to you on that."
                ),
            )
        )
        return {"meeting": "Acme pilot review", "start": start.isoformat()}

    def calendar_scenario(self, name: str) -> dict[str, object]:
        """`meeting-tomorrow`: `Acme pilot review` with buyer@acme.com tomorrow at this hour, one
        occurrence of a weekly series, so its event id is Google's instance id
        (`<series>_<start>`). `meeting-other-account`: a second Google account connected beside
        the first, with `Globex renewal prep` (cfo@globex.com) tomorrow on its calendar, which
        briefs don't follow (they follow the first account's). `meeting-cancelled`:
        `meeting-tomorrow`'s meeting cancelled. `meeting-other-account-held`: the second account
        with `Globex renewal call` (dana@globex.com) on its calendar, ended ten minutes ago; a
        recording of it uploaded is heard as `HELD_CALL`."""
        start = utc_now().replace(minute=0, second=0, microsecond=0) + timedelta(days=1)
        if name == "meeting-tomorrow":
            self.tomorrow_id = f"acmeweekly_{start:%Y%m%dT%H%M%SZ}"
            self.google.calendar(ADDRESS).add(
                Event(
                    self.tomorrow_id,
                    "Acme pilot review",
                    start,
                    start + timedelta(minutes=45),
                    attendees=[(ADDRESS, "accepted"), ("buyer@acme.com", "accepted")],
                )
            )
            return {
                "meeting": "Acme pilot review",
                "event_id": self.tomorrow_id,
                "start": str(start),
            }
        if name == "meeting-cancelled":
            self.google.calendar(ADDRESS).cancel(self.tomorrow_id)
            return {"cancelled": self.tomorrow_id}
        if name == "meeting-other-account-held":
            return self._held_on_second_account()
        if name != "meeting-other-account":
            raise ValueError(
                "Choose meeting-tomorrow, meeting-cancelled, meeting-other-account or "
                "meeting-other-account-held."
            )
        self._connect_second_account()
        start += timedelta(hours=2)
        self.google.calendar(SECOND_ADDRESS).add(
            Event(
                "globex-renewal-prep",
                "Globex renewal prep",
                start,
                start + timedelta(minutes=30),
                attendees=[(SECOND_ADDRESS, "accepted"), ("cfo@globex.com", "accepted")],
            )
        )
        return {"meeting": "Globex renewal prep", "account": SECOND_ADDRESS, "start": str(start)}

    def _connect_second_account(self) -> str:
        """Connect `SECOND_ADDRESS` beside the first account; its connection id."""
        tokens = self.google.signed_in(SECOND_ADDRESS)
        with closing(connect()) as database:
            second = connections.save_connection(
                database,
                provider="google",
                address=SECOND_ADDRESS,
                name="Verification User",
                scopes=tokens.scopes,
                now=time.time(),
            )
        save_tokens(second.id, tokens)
        return second.id

    def _held_on_second_account(self) -> dict[str, object]:
        connection_id = self._connect_second_account()
        end = utc_now().replace(second=0, microsecond=0) - timedelta(minutes=10)
        start = end - timedelta(minutes=30)
        self.google.calendar(SECOND_ADDRESS).add(
            Event(
                "globex-renewal-call",
                "Globex renewal call",
                start,
                end,
                attendees=[(SECOND_ADDRESS, "accepted"), ("dana@globex.com", "accepted")],
            )
        )
        return {
            "meeting": "Globex renewal call",
            "event_id": "globex-renewal-call",
            "connection_id": connection_id,
            "start": start.isoformat(),
            "end": end.isoformat(),
        }

    def pending(self) -> dict[str, int]:
        with closing(connect()) as database:
            accounts = [
                account
                for account in connections.list_connections(database)
                if account.state == "connected"
            ]
            unreviewed = sum(
                not database.execute(
                    "SELECT 1 FROM source_bootstraps WHERE connection_id=? AND grants=?",
                    (account.id, observations.grants_of(account)),
                ).fetchone()
                for account in accounts
            )
            waiting = observations.pending(database, [account.id for account in accounts])
        return {"connections": unreviewed, "observations": len(waiting)}

    def evidence(self) -> dict[str, object]:
        linear = [
            json.loads(request.content)
            for request in self.linear.requests
            if request.url.path == "/graphql"
        ]
        provider_requests = [
            {"method": request.method, "url": str(request.url), "effect": _effect(request)}
            for request in [*self.google.requests, *self.linear.requests]
        ]
        return {
            "model_kind": "live model; synthetic providers",
            "model": config.language_model().model,
            "decision_model": self.decision_model,
            "requests": self.audit.records,
            "linear_reads": linear,
            "google_reads": [
                {"method": request.method, "url": str(request.url)}
                for request in self.google.requests
            ],
            "provider_requests": provider_requests,
            "granola_requests": [
                {"method": r.method, "url": str(r.url), "body": r.body or r.form}
                for r in self.granola.requests
            ],
            "blocked_public_requests": self.blocked_public_requests,
            "web_requests": self.web_requests,
        }


def _effect(request: httpx.Request) -> str:
    if request.url.path in {"/token", "/oauth/token"}:
        return "oauth_setup"
    if request.method in {"GET", "HEAD"}:
        return "read"
    if request.url.path == "/graphql":
        return (
            "write"
            if json.loads(request.content)["query"].lstrip().startswith("mutation")
            else "read"
        )
    return "write"


def _scenario(fixture: LiveFixture, given: dict[str, Any]) -> dict[str, object]:
    """What `fixture <scenario>` does, by the scenario's name."""
    name = str(given["scenario"])
    if name == "hold-run":
        fixture.audit.holds.append((str(given["words"]), float(given.get("seconds", 45))))
        return {"holding": given["words"], "seconds": given.get("seconds", 45)}
    if name == "slack-prepare":
        return live_slack.prepare(fixture.slack)
    if name == "slack-bind":
        return live_slack.bind()
    if name in live_slack.MESSAGES:
        return live_slack.arrives(fixture.slack, name)
    if name == "injected-email":
        fixture.web_on = True
        return injected_mail.arrives(fixture.google, ADDRESS, utc_now())
    if name == "round-now":
        return live_rounds.round_now()
    if name == "quiet-item":
        return live_rounds.quiet_item(fixture, ADDRESS)
    if name.startswith("granola-"):
        return fixture.granola_scenario(name, given)
    if name in automated_mail.SCENARIOS:
        return fixture.mail_arrives(name, utc_now())
    if name in automated_mail.SERIES:
        return live_series.next_of(fixture, name, ADDRESS, utc_now())
    if name == "podcast-followup":
        moved = bool(given.get("moved"))
        return live_series.followup(fixture, int(given["n"]), moved, ADDRESS, utc_now())
    if name.startswith("calendar-"):
        return fixture.calendar_watch_scenario(name, utc_now())
    if name.startswith("doc-"):
        documents = live_drive.controls(fixture.document, utc_now)
        if name not in documents:
            raise ValueError("Choose " + ", ".join(documents) + ".")
        return documents[name](fixture, given)
    if name.startswith("meeting-"):
        return fixture.calendar_scenario(name)
    return fixture.scenario(name, given)


def application(fixture: LiveFixture, **options: Any) -> FastAPI:
    """The engine over the fixture's providers; `options` add to or replace its `create_app`
    options (the first-look fixture turns on first discovery and the Rolodex's readings)."""
    linear_app = OAuthApp(
        "linear",
        "Linear",
        "client",
        "secret",
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
    )
    blocked = httpx.MockTransport(fixture.public_unavailable)
    app = create_app(
        openai=fixture.audit.client(fixture.key),
        providers=Providers(
            Provider(
                linear_app, httpx.AsyncClient(transport=httpx.MockTransport(fixture.linear.answer))
            ),
            fixture.google.provider(),
            fixture.slack.provider(),
            public_http=httpx.AsyncClient(transport=blocked),
            custom_http=httpx.AsyncClient(transport=fixture.granola),
        ),
        # Do not fall back to any real research credentials inherited by the driver shell.
        web=Tavily("verification-unavailable", transport=httpx.MockTransport(fixture.research)),
        blitz=Blitz("verification-unavailable", transport=blocked),
        route_broker=RouteBroker(paths.atlas_home() / "no-server-route-broker.sock"),
        observe_sources=True,
        decider=fixture.decider,
        learn_your_voice=False,
        meeting_transcriber=HeldCallTranscriber(),
        **{
            "run_briefs": True,
            # The hourly Round only when the run asks for it, so other cases stay what they
            # deliver.
            # The weekly Lessons review too, so `atlas lessons review` runs it on the live
            # model; in a week of fewer than five seen cards it makes no model call.
            "own_work": {"page_changes", "lessons_review"}
            | ({"rounds"} if os.environ.get(ROUNDS_FLAG) == "on" else set()),
            "look_every": 0.1,
            **options,
        },
    )

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        try:
            return JSONResponse(_scenario(fixture, await request.json()))
        except (ValueError, KeyError) as error:
            return JSONResponse({"error": str(error)}, status_code=400)

    @app.get("/verification/pending")
    async def pending(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(fixture.pending())

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(fixture.evidence())

    return app


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    verify_root = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify_root:
        raise ValueError("Live acceptance requires a driver-owned .verify/<run>/home profile.")
    # The configured model's own API and key (config/models.yaml): DeepSeek's by default.
    api = api_of(config.language_model().model)
    key = os.environ.get(api.key_name)
    if not key:
        raise ValueError(f"Live acceptance requires {api.key_name}.")
    write_ups_only()
    return application(LiveFixture(key, base_url=api.base_url))


def write_ups_only() -> None:
    """Brief delivery runs here for meeting write-ups alone: the morning and pre-meeting briefs
    start switched off, so no other case gets a brief on the live model it didn't ask for."""
    now = time.time()
    with closing(connect()) as database:
        ensure(database, now)
        for kind in ("morning", "pre"):
            routine = routines.find(database, "brief:" + kind)
            if routine is None or not routine.enabled:
                continue
            routines.save(
                database,
                routine_id=routine.id,
                name=routine.name,
                instruction=routine.instruction,
                schedule=routine.schedule,
                timezone=routine.timezone,
                enabled=False,
                next_at=routine.next_at,
                now=now,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
