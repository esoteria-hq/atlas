"""The suggestions corpus's engine (`up --fixture live-suggestions`, features/suggestions.md): the
configured model live, over a synthetic Google holding one corpus user's calendar and mail
(suggestions_world.py), with nothing else of Atlas's own work running, so what the pages suggest
rests only on what the seed wrote. No brief is written here (the seed writes each), but a seeded
write-up is still read into parts by the model, as every write-up is. Every model request is kept
whole (its output's name, its instructions, its input and its answer) for the lever to read at
`/verification/evidence`.

Scenarios (`$V fixture <words>`): `setup seller` or `setup founder` puts that user's day on the
calendar and their mail in Gmail, connects Google as them, names them, sets the user's time zone
to the run's (TZ, else UTC) and writes `suggestions-world.json` in the profile for the seed."""

import argparse
import json
import os
import ssl
import sys
from contextlib import closing
from datetime import timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import httpx2
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import suggestions_world as world_data
from suggestions_users import USERS, WORLDS

from atlas import config, paths
from atlas.api import brief_delivery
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
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import Mail

KEPT_REQUESTS = 600


def _no_brief(*_: object, **__: object) -> None:
    return None


# Briefs are the seed's: delivery writes none of its own (a morning brief, a meeting's brief or
# write-up written by an agent run mid-corpus would change the pages between visits).
for _part in ("morning", "premeetings", "postmeetings"):
    if hasattr(brief_delivery, _part):
        setattr(brief_delivery, _part, _no_brief)


class Recorder(httpx2.AsyncBaseTransport):
    """Every Responses request whole, and the text it answered."""

    def __init__(self, upstream: httpx2.AsyncBaseTransport, base_url: str) -> None:
        self.upstream = upstream
        self.base_url = base_url
        self.records: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(await request.aread() or b"{}")
        record: dict[str, Any] = {
            "at": utc_now().isoformat(),
            "format": ((body.get("text") or {}).get("format") or {}).get("name"),
            "instructions": body.get("instructions", ""),
            "input": [_input_text(item) for item in body.get("input", [])],
            "output": "",
        }
        self.records.append(record)
        del self.records[:-KEPT_REQUESTS]
        response = await self.upstream.handle_async_request(request)
        answer = await response.aread()
        record["status"] = response.status_code
        record["output"] = _output_text(answer.decode(errors="replace"))
        # The body is read and decoded here, so it goes on without the headers of its encoding.
        headers = [
            (name, value)
            for name, value in response.headers.items()
            if name.lower() not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx2.Response(response.status_code, headers=headers, content=answer)

    def client(self, key: str) -> Any:
        from openai import AsyncOpenAI

        return AsyncOpenAI(
            api_key=key,
            base_url=self.base_url,
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=self, timeout=120),
        )


def _input_text(item: dict[str, Any]) -> dict[str, Any]:
    content = item.get("content")
    if isinstance(content, list):
        content = "\n".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return {"role": item.get("role", item.get("type")), "text": content}


def _output_text(answer: str) -> str:
    """The answer's text: a stream's deltas joined, or a whole reply's output text."""
    if "data:" not in answer:
        try:
            whole = json.loads(answer)
        except json.JSONDecodeError:
            return answer[:4000]
        return "".join(
            part.get("text", "")
            for item in whole.get("output", [])
            for part in item.get("content", []) or []
        )
    text = ""
    for line in answer.splitlines():
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        try:
            event = json.loads(line[5:])
        except json.JSONDecodeError:
            continue
        if event.get("type") == "response.output_text.delta":
            text += event.get("delta", "")
    return text


def upstream() -> httpx2.AsyncHTTPTransport:
    """The model's host as the shell reaches it: through its HTTPS proxy and that proxy's
    certificates when the shell has them (a container whose proxy holds the key), else direct."""
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not proxy:
        return httpx2.AsyncHTTPTransport()
    certificates = os.environ.get("SSL_CERT_FILE")
    verify = ssl.create_default_context(cafile=certificates) if certificates else True
    return httpx2.AsyncHTTPTransport(proxy=proxy, verify=verify)


class SuggestionsFixture:
    def __init__(self, key: str, base_url: str) -> None:
        self.recorder = Recorder(upstream(), base_url)
        self.key = key
        self.google = FakeGoogle()
        self.set_up: dict[str, Any] | None = None

    def scenario(self, words: str) -> dict[str, Any]:
        name, *rest = words.split()
        if name == "setup" and len(rest) == 1 and rest[0] in USERS:
            return self._setup(WORLDS[rest[0]])
        raise ValueError(f"Choose setup {' or setup '.join(USERS)}.")

    def _setup(self, world: world_data.World) -> dict[str, Any]:
        if self.set_up is not None:
            raise ValueError(f"This run is already {self.set_up['user']}'s.")
        now = utc_now()
        at = world_data.anchor(now)
        zone_name = os.environ.get("TZ") or "UTC"
        zone = ZoneInfo(zone_name)
        problem = world_data.day_left_problem(world, at, zone)
        if problem:
            raise ValueError(problem)
        config.save_rep_timezone(zone_name)
        config.save_rep_name(world.name)
        calendar = self.google.calendar(world.email)
        for meeting in world.meetings:
            start, end = world_data.meeting_times(meeting, at, zone)
            calendar.add(
                Event(
                    meeting.event_id,
                    meeting.title,
                    start,
                    end,
                    attendees=[(world.email, "accepted")]
                    + [(guest, "accepted") for guest in meeting.guests],
                    organizer=meeting.organizer or world.email,
                    description=meeting.description,
                    meet_link="https://meet.google.com/abc-defg-hij",
                )
            )
        for mail in world.mail:
            sent = now - timedelta(days=mail.days_back)
            self.google.mailbox(world.email).add(
                Mail(
                    mail.thread,
                    mail.sender,
                    mail.subject,
                    text=mail.text,
                    to=f"{world.name} <{world.email}>",
                    date=format_datetime(sent),
                    received=int(sent.timestamp() * 1000),
                )
            )
        tokens = self.google.signed_in(world.email)
        with closing(connect()) as database:
            google = save_connection(
                database,
                provider="google",
                address=world.email,
                name=world.name,
                scopes=tokens.scopes,
                now=now.timestamp(),
            )
        save_tokens(google.id, tokens)
        self.set_up = {
            "user": world.user,
            "anchor": at.isoformat(),
            "zone": zone_name,
            "google": google.id,
        }
        (paths.atlas_home() / "suggestions-world.json").write_text(json.dumps(self.set_up))
        return self.set_up

    def evidence(self, format_name: str | None) -> dict[str, Any]:
        return {
            "model_kind": "live model; synthetic Google",
            "model": config.language_model().model,
            "world": self.set_up,
            "model_requests": [
                record
                for record in self.recorder.records
                if format_name is None or record["format"] == format_name
            ],
        }


def application(fixture: SuggestionsFixture) -> FastAPI:
    blocked = httpx.MockTransport(
        lambda request: httpx.Response(503, json={"error": "No synthetic public source."})
    )
    app = create_app(
        openai=fixture.recorder.client(fixture.key),
        providers=Providers(
            fixture.google.provider(), public_http=httpx.AsyncClient(transport=blocked)
        ),
        web=Tavily("verification-unavailable", transport=blocked),
        blitz=Blitz("verification-unavailable", transport=blocked),
        route_broker=RouteBroker(paths.atlas_home() / "no-server-route-broker.sock"),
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
        found = fixture.evidence(request.query_params.get("format"))
        return JSONResponse(json.loads(json.dumps(found, default=str)))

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
    return application(SuggestionsFixture(key, api.base_url))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
