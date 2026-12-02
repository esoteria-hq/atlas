"""Throwaway real API with scripted first-discovery mail and model; no live account or effects."""

import argparse
import sys
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import uvicorn
from fastapi import Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.providers import Providers
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import Hold, ToolCall
from tests.fakes.google_data import Mail

ADDRESS = "rep@verification.example"


def app_factory():
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    google = FakeGoogle(utc_now)
    google.accept_code("verification-discovery-code", ADDRESS, name="Verification Rep")
    now = datetime.now(UTC)
    quote = "We want to restart our evaluation. Could you send the pilot pricing?"
    google.mailbox(ADDRESS).add(
        Mail(
            "pilot",
            sender="Sarah <sarah@buyer.example>",
            to=ADDRESS,
            subject="Restart the pilot",
            text=quote,
            date=format_datetime(now - timedelta(days=5)),
            received=int((now - timedelta(days=5)).timestamp() * 1000),
        )
    )
    model = scripted_model()
    hold = Hold()
    script_discovery(
        model,
        hold,
        ToolCall(
            "PublishFirstDiscovery",
            {
                "title": "Sarah wants to restart the pilot",
                "text": "Sarah asked to restart the evaluation five days ago. Her request is still "
                "unanswered in the current conversation.",
                "category": "grow",
                "reason": "A buyer wants to restart an evaluation.",
                "kind": "request",
                "thread_id": "pilot",
                "message_id": "pilot-1",
                "quote": quote,
                "urgent": False,
            },
        ),
    )
    model.reply("There are no further independent obligations in this conversation.")
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=model.client(),
        providers=Providers(google.provider(), public_http=blocked),
        discover_mail=True,
        observe_sources=True,
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.post("/verification/scenario")
    async def scenario(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given = await request.json()
        if given.get("scenario") != "release":
            return JSONResponse({"error": "Only release is supported."}, status_code=400)
        hold.release()
        return JSONResponse({"released": True})

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "requests": model.requests,
                "mail_sent": len(google.mailbox(ADDRESS).sent),
                "google_reads": [{"method": r.method, "url": str(r.url)} for r in google.requests],
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
