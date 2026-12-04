"""Throwaway real API for a downloaded Atlas connecting Google, Microsoft and Slack through
Esoteria's desktop apps built into it: the key file holds stand-in desktop clients and no hosted
ones, and their requests reach a scripted Google, Microsoft and Slack (`tests.fakes`) that each
take one consent code, so a sign-in comes back to the engine's root and connects with no real
account. Slack's takes its code only with PKCE's verifier and no secret; its sign-in returns to
Esoteria's https page, which the driver stands in for by bringing the code to the engine's root.
`/verification/evidence` lists each token request the engine sent: its client ID, return address
and grant, and whether it carried a secret (never the secret itself) or a verifier."""

import argparse
import os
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
from atlas.integrations.providers import Providers
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace

# The consent pages' codes: the driver brings each back to `/` as the vendor's page would.
GOOGLE_CODE = "verification-built-in-google-code"
MICROSOFT_CODE = "verification-built-in-microsoft-code"
SLACK_CODE = "verification-built-in-slack-code"
ADDRESS = "user@verification.example"
# Stand-ins for the clients the signed Mac download carries.
BUILT_IN = {
    "GOOGLE_DESKTOP_CLIENT_ID": "verification-desktop.apps.googleusercontent.com",
    "GOOGLE_DESKTOP_CLIENT_SECRET": "verification-desktop-secret",
    "MS_DESKTOP_CLIENT_ID": "00000000-0000-0000-0000-00000000beef",
    "SLACK_DESKTOP_CLIENT_ID": "1111.desktop",
}


class _Vendors(httpx.AsyncBaseTransport):
    """Google's, Microsoft's and Slack's fakes behind one client, by host."""

    def __init__(self, google: FakeGoogle, microsoft: FakeMicrosoft, slack: FakeSlack) -> None:
        self.google, self.microsoft, self.slack = google, microsoft, slack

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host.endswith("slack.com"):
            return await self.slack.handle_async_request(request)
        microsoft = host.endswith(("microsoftonline.com", "microsoft.com"))
        return await (self.microsoft if microsoft else self.google).handle_async_request(request)


def app_factory():
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    os.environ.update(BUILT_IN)
    vendors = _Vendors(FakeGoogle(utc_now), FakeMicrosoft(), FakeSlack(utc_now))
    vendors.google.accept_code(GOOGLE_CODE, ADDRESS, name="Verification User")
    vendors.microsoft.accept_code(MICROSOFT_CODE, ADDRESS, name="Verification User")
    vendors.slack.accept_desktop_code(
        SLACK_CODE,
        SlackWorkspace("T0VERIFY", "Verification", "verification"),
        SlackMember("U0VERIFY", ADDRESS, real_name="Verification User"),
        challenge=None,
    )
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    app = create_app(
        openai=scripted_model().client(),
        providers=Providers(
            public_http=blocked, own_app_http=lambda: httpx.AsyncClient(transport=vendors)
        ),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        requests = [*vendors.google.requests, *vendors.microsoft.requests]
        exchanges = [
            {
                "url": str(each.url),
                "grant_type": each.form.get("grant_type"),
                "client_id": each.form.get("client_id"),
                "redirect_uri": each.form.get("redirect_uri"),
                "sent_a_secret": "client_secret" in each.form,
            }
            for each in requests
            if each.form.get("grant_type")
        ]
        exchanges += [
            {
                "url": str(each.url),
                "grant_type": each.form.get("grant_type", "authorization_code"),
                "client_id": each.form.get("client_id"),
                "redirect_uri": each.form.get("redirect_uri"),
                "sent_a_secret": "client_secret" in each.form or "authorization" in each.headers,
                "sent_a_verifier": bool(each.form.get("code_verifier")),
            }
            for each in vendors.slack.calls("oauth.v2.access")
        ]
        return JSONResponse(
            {
                "model_kind": "scripted: real engine and UI, no live-model judgment",
                "consent_codes": {
                    "google": GOOGLE_CODE,
                    "microsoft": MICROSOFT_CODE,
                    "slack": SLACK_CODE,
                },
                "built_in_client_ids": {
                    "google": BUILT_IN["GOOGLE_DESKTOP_CLIENT_ID"],
                    "microsoft": BUILT_IN["MS_DESKTOP_CLIENT_ID"],
                    "slack": BUILT_IN["SLACK_DESKTOP_CLIENT_ID"],
                },
                "token_requests": exchanges,
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
