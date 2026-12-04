"""Throwaway real API for a Self-hosted Atlas connecting Google through the user's own app: no
client of Esoteria's, and the own app's requests reach a scripted Google (`tests.fakes.fake_google`)
that takes one consent code, so a sign-in comes back through `/oauth/callback` and connects with
no real Google account. `/verification/evidence` lists each token request the engine sent: its
client ID, return address and grant, and whether the secret it carried is the one the user saved
(never the secret itself)."""

import argparse
import sys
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
from atlas.integrations import own_apps
from atlas.integrations.providers import Providers
from tests.fakes.fake_google import FakeGoogle

# The consent page's code: the driver brings it back to `/oauth/callback` as Google's page would.
CODE = "verification-own-app-code"
ADDRESS = "user@verification.example"


def app_factory():
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    google = FakeGoogle(utc_now)
    google.accept_code(CODE, ADDRESS, name="Verification User")
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=scripted_model().client(),
        providers=Providers(
            public_http=blocked, own_app_http=lambda: httpx.AsyncClient(transport=google)
        ),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        saved = own_apps.load("google")
        exchanges = [
            {
                "url": str(each.url),
                "grant_type": each.form.get("grant_type"),
                "client_id": each.form.get("client_id"),
                "redirect_uri": each.form.get("redirect_uri"),
                "client_secret_is_the_saved_one": saved is not None
                and each.form.get("client_secret") == saved.client_secret,
            }
            for each in google.requests
            if each.url.path == "/token"
        ]
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "consent_code": CODE,
                "token_requests": exchanges,
                "google_reads": [f"{r.method} {r.url.host}{r.url.path}" for r in google.requests],
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
