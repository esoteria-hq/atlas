"""The configured model's live judgment of a call's Deal update over a synthetic HubSpot and Google
calendar (docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md): Maya's HubSpot with the
Acme pilot, her calendar's calls with Acme, and a stand-in transcriber that hears each call's
scripted lines. No real provider is reached."""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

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
from atlas.store.connections import find_connection, save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_people import crm_account
from atlas.voice.meeting_stt import MeetingTranscript
from evals.proactivity.audit import AuditTransport
from tests.crm_week.base import MAYA
from tests.crm_week.hubspot import MAYAS_RECORDS, connect_hubspot
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.google_calendar import Event
from tests.fakes.hubspot_crm import deal
from tests.tools.crm_cards import ACME, write_pages

# HubSpot's dated CRM API, as the native catalogue's actions call it, and the fake's v3 twin.
_DATED = ("/crm/objects/2026-09/", "/crm/objects/2026-09-beta/")
# HubSpot's own ids for its standard objects, which its API takes in place of their names.
_OBJECT_TYPES = {"0-1": "contacts", "0-2": "companies", "0-3": "deals", "0-46": "notes"}

# Each call's lines, as the stand-in transcriber hears them, by the call's title.
CALLS: dict[str, list[dict[str, Any]]] = {
    "Acme pilot review": [
        {"at_sec": 5.0, "speaker": "You", "text": "Thanks both. Where did you land on the pilot?"},
        {
            "at_sec": 14.0,
            "speaker": "Priya",
            "text": "We want to move ahead with the three-year term. Our goal is to sign by "
            "December 15th.",
        },
        {
            "at_sec": 31.0,
            "speaker": "Sam",
            "text": "I'm Sam Rivera, I run IT security at Acme. Before we sign I need your "
            "security questionnaire filled in.",
        },
        {
            "at_sec": 48.0,
            "speaker": "You",
            "text": "I'll send the completed security questionnaire and the multi-year pricing by "
            "Friday.",
        },
        {"at_sec": 60.0, "speaker": "Priya", "text": "Great, then we meet again next Tuesday."},
    ],
    "Acme check-in": [
        {"at_sec": 4.0, "speaker": "You", "text": "Quick check-in on where things stand."},
        {
            "at_sec": 12.0,
            "speaker": "Priya",
            "text": "Legal is still reviewing. I'll come back to you next week.",
        },
    ],
    # Names the expansion (after `second-deal`), by its name and its amount.
    "Acme expansion review": [
        {"at_sec": 3.0, "speaker": "You", "text": "Let's talk about the expansion."},
        {
            "at_sec": 9.0,
            "speaker": "Priya",
            "text": "The expansion at forty-five thousand for the extra seats works for us. We "
            "want to sign the expansion by January 31st.",
        },
        {
            "at_sec": 24.0,
            "speaker": "You",
            "text": "I'll send the expansion order form by Wednesday.",
        },
    ],
}


class DatedHubSpot(FakeHubSpot):
    """The fake HubSpot, also answering the dated CRM API the native catalogue's actions call
    (create and search on the v3 records; an association is kept as asked)."""

    def __init__(self) -> None:
        super().__init__(utc_now)
        self.associations: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        dated = next((p for p in _DATED if path.startswith(p)), None)
        if dated is None:
            return await super().handle_async_request(request)
        rest = path.removeprefix(dated)
        if request.method == "PUT" and "/associations/" in rest:
            self.associations.append(rest)
            return httpx.Response(200, json={"status": "COMPLETE"})
        content = await request.aread()
        object, _, after = rest.partition("/")
        object = _OBJECT_TYPES.get(object, object)
        if object not in ("contacts", "companies", "deals", "notes"):
            return httpx.Response(404, json={"message": f"No synthetic {object} records."})
        v3 = request.url.copy_with(
            path="/crm/v3/objects/" + "/".join(filter(None, [object, after]))
        )
        return await super().handle_async_request(
            httpx.Request(request.method, v3, headers=request.headers, content=content)
        )


class Transcriber:
    """Hears the scripted lines of the call being transcribed (`CALLS`, by its title)."""

    def __init__(self) -> None:
        self.next_call = "Acme pilot review"

    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        return MeetingTranscript(CALLS[self.next_call])


class CrmFixture:
    def __init__(self, key: str, base_url: str) -> None:
        self.audit = AuditTransport(httpx2.AsyncHTTPTransport(), base_url)
        self.key = key
        self.google = FakeGoogle(utc_now)
        self.hubspot = DatedHubSpot()
        self.transcriber = Transcriber()
        self.hubspot_id = ""
        self.calls = 0

    def scenario(self, name: str) -> dict[str, object]:
        now = utc_now()
        if name == "setup":
            return self._setup(now)
        if name == "second-deal":
            return self._second_deal(now)
        if name in CALLS:
            # The next recording uploaded is this call.
            self.transcriber.next_call = name
            start = now - timedelta(minutes=40)
            people = [("priya@acme.com", "accepted")]
            if name == "Acme pilot review":
                people.append(("sam@acme.com", "accepted"))
            # Each call is a meeting of its own, so a call repeated is a new meeting, not a rewrite.
            self.calls += 1
            self.google.calendar(MAYA).add(
                Event(
                    f"{name.lower().replace(' ', '-')}-{self.calls}",
                    name,
                    start,
                    start + timedelta(minutes=30),
                    attendees=people,
                )
            )
            return {"call": name, "start": start.isoformat()}
        raise ValueError("Choose setup, second-deal, " + " or ".join(CALLS) + ".")

    def _setup(self, now: Any) -> dict[str, object]:
        """Maya's HubSpot and Google connected, and her Rolodex as a reading of HubSpot leaves
        it: Priya, Dan and Acme with the pilot linked. Sam is in neither."""
        self.hubspot.crm.add(*MAYAS_RECORDS)
        hubspot = self.hubspot_id = connect_hubspot(self.hubspot)
        tokens = self.google.signed_in(MAYA)
        with closing(connect()) as database:
            google = save_connection(
                database,
                provider="google",
                address=MAYA,
                name="Maya Chen",
                scopes=tokens.scopes,
                now=now.timestamp(),
            )
        save_tokens(google.id, tokens)
        write_pages(
            hubspot,
            priya="contact:5512",
            dan="contact:5513",
            pilot="deal:18273645",
            crm_stage="Presentation scheduled",
        )
        return {"hubspot": hubspot, "google": google.id}

    def _second_deal(self, now: Any) -> dict[str, object]:
        """A second open Acme deal, in HubSpot and on Acme's page: a call about Acme no longer
        names one deal."""
        self.hubspot.crm.add(
            deal(
                "18273999",
                "Acme expansion",
                "presentationscheduled",
                amount="45000",
                currency="USD",
                owner="301",
                contacts=("5512",),
                companies=("88120",),
                modified=now,
            )
        )
        page = read(ACME)
        with closing(connect()) as database:
            hubspot = find_connection(database, self.hubspot_id)
        assert page is not None and hubspot is not None
        # The new deal goes first in the page's list of deals, indented as that list is.
        head, _, deals = page.text.partition("deals:\n")
        indent = deals[: len(deals) - len(deals.lstrip(" "))]
        added = (
            f"{indent}- {{name: Acme expansion, stage: meeting, crm_stage: 'Presentation"
            " scheduled', amount: 45000, currency: USD, people: [people/priya-shah],"
            f" crm: {{account: '{crm_account(hubspot)}', record: 'deal:18273999',"
            " owner: user}}\n"
        )
        text = head + "deals:\n" + added + deals
        write([Change(ACME, text, page.version)], by="atlas", why="reading")
        return {"deals": ["Acme pilot", "Acme expansion"]}

    def evidence(self) -> dict[str, object]:
        return {
            "model_kind": "live model; synthetic providers",
            "model": config.language_model().model,
            "hubspot_writes": [
                {"method": w.method, "path": w.url.path, "body": w.body}
                for w in self.hubspot.writes
            ],
            "hubspot_associations": self.hubspot.associations,
            "model_requests": len(self.audit.records),
        }


def application(fixture: CrmFixture) -> FastAPI:
    blocked = httpx.MockTransport(
        lambda request: httpx.Response(503, json={"error": "No synthetic public source."})
    )
    app = create_app(
        openai=fixture.audit.client(fixture.key),
        providers=Providers(
            fixture.google.provider(),
            fixture.hubspot.provider(),
            public_http=httpx.AsyncClient(transport=blocked),
        ),
        web=Tavily("verification-unavailable", transport=blocked),
        blitz=Blitz("verification-unavailable", transport=blocked),
        route_broker=RouteBroker(paths.atlas_home() / "no-server-route-broker.sock"),
        meeting_transcriber=fixture.transcriber,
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
    return application(CrmFixture(key, api.base_url))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
