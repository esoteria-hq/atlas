"""Throwaway real API for a downloaded Atlas connecting Google, Microsoft, Slack, Linear and
GitHub through Esoteria's desktop apps built into it: the key file holds stand-in desktop clients
and no hosted ones, and their requests reach a scripted Google, Microsoft, Slack, Linear and GitHub
(`tests.fakes`), so a sign-in connects with no real account. Google, Microsoft and Slack each take
one consent code, brought back to the engine's root. Slack's takes its code only with PKCE's
verifier and no secret; its sign-in returns to Esoteria's https page, which the driver stands in
for by bringing the code to the engine's root. Linear takes any code at `http://localhost:<port>`,
but only with a verifier and no secret. GitHub signs in by code: it answers that the user hasn't
entered it yet until the driver says what GitHub answers next (`POST /verification/github` with
`{"said": "token"}`, `"expired_token"` or `"access_denied"`).

Linear, GitHub, Figma, Pipedrive and Notion also take one good key each (`keys` in the evidence),
each only as its vendor takes it (Linear's alone, Figma's in X-Figma-Token, Pipedrive's in
x-api-token, GitHub's and Notion's as a Bearer); any other key is refused.

With `--offered` the key file holds none of the desktop apps' IDs, as on an Atlas installed with
the one-line command: a stand-in for Atlas on another computer, which the app connected to it
offers its own (`connector.built_in.offer`). `--host 0.0.0.0` serves it at the container's own
address, as the installer's `--listen` does.
`/verification/evidence` lists each token request the engine sent: its client ID, return address
and grant, and whether it carried a secret (never the secret itself) or a verifier, and GitHub's
code requests."""

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import uvicorn
from fastapi import FastAPI, Request
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.harness.agent import utc_now
from atlas.integrations.figma import figma_app
from atlas.integrations.notion import notion_app
from atlas.integrations.pipedrive import pipedrive_app
from atlas.integrations.providers import Provider, Providers
from tests.api.test_ws_figma import Figma
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_notion import Notion
from tests.crm_week.pipedrive import MAYA_IN_PIPEDRIVE
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_pipedrive import FakePipedrive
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
    "LINEAR_DESKTOP_CLIENT_ID": "verification-linear-desktop",
    "ATLAS_GITHUB_DESKTOP_CLIENT_ID": "Ov23verificationdesktop",
}
# The one key each vendor takes; any other is refused.
LINEAR_KEY = "lin_api_verification0000000000000000000000000000"
FIGMA_TOKEN = "figd_verification000000000000000000000000000"
NOTION_SECRET = "ntn_verification00000000000000000000000000000000"


def _refused() -> httpx.Response:
    return httpx.Response(401, json={"message": "Authentication required"})


class _Linear(Linear):
    """Linear's token endpoint taking a code only with PKCE's verifier and no secret, and its API
    taking the sign-in's token as a Bearer or the one good key alone."""

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            form = dict(parse_qsl(request.content.decode()))
            if "client_secret" in form or (
                form.get("grant_type") == "authorization_code" and not form.get("code_verifier")
            ):
                self.requests.append(request)
                return httpx.Response(400, json={"error": "invalid_client"})
            return super().answer(request)
        if request.url.path == "/graphql" and request.headers.get("authorization") not in (
            "Bearer access",
            LINEAR_KEY,
        ):
            self.requests.append(request)
            return _refused()
        return super().answer(request)


class _Notion(Notion):
    """Notion with an internal integration in the Verification workspace, taking its one secret."""

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {NOTION_SECRET}":
            return _refused()
        if request.url.path == "/v1/users/me":
            self.requests.append(request)
            bot = {"workspace_name": "Verification", "workspace_id": "workspace-verification"}
            return httpx.Response(
                200,
                json={
                    "object": "user",
                    "id": "bot-atlas",
                    "type": "bot",
                    "name": "Atlas",
                    "bot": {"owner": {"type": "workspace", "workspace": True}, **bot},
                },
            )
        return super().answer(request)


class _GitHub(FakeGitHub):
    """GitHub whose device flow says the code isn't entered until the driver says otherwise."""

    def __init__(self) -> None:
        super().__init__(utc_now)
        self.device_answers = []

    def _device(self, path: str, form: dict[str, str]) -> httpx.Response | None:
        if (
            path == "/login/oauth/access_token"
            and "device_code" in form
            and not self.device_answers
        ):
            self.device_answers.append("authorization_pending")
        return super()._device(path, form)


class _Vendors(httpx.AsyncBaseTransport):
    """Google's, Microsoft's and Slack's fakes behind one client, by host."""

    def __init__(self, google: FakeGoogle, microsoft: FakeMicrosoft, slack: FakeSlack) -> None:
        self.google, self.microsoft, self.slack = google, microsoft, slack
        self.linear, self.github, self.figma = _Linear(), _GitHub(), Figma()
        self.notion, self.pipedrive = _Notion(), FakePipedrive(utc_now)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        await request.aread()
        if host.endswith("slack.com"):
            return await self.slack.handle_async_request(request)
        if host.endswith("linear.app"):
            return self.linear.answer(request)
        if host.endswith("figma.com"):
            if request.headers.get("x-figma-token") != FIGMA_TOKEN:
                return _refused()
            return self.figma.answer(request)
        if host == "api.notion.com":
            return self.notion.answer(request)
        if host.endswith("pipedrive.com"):
            return await self.pipedrive.handle_async_request(request)
        if host.endswith(("github.com", "githubcopilot.com")):
            return await self.github.handle_async_request(request)
        microsoft = host.endswith(("microsoftonline.com", "microsoft.com"))
        return await (self.microsoft if microsoft else self.google).handle_async_request(request)


def _vendors() -> _Vendors:
    """Every scripted vendor, each taking its one consent code."""
    vendors = _Vendors(FakeGoogle(utc_now), FakeMicrosoft(), FakeSlack(utc_now))
    vendors.google.accept_code(GOOGLE_CODE, ADDRESS, name="Verification User")
    vendors.microsoft.accept_code(MICROSOFT_CODE, ADDRESS, name="Verification User")
    vendors.slack.accept_desktop_code(
        SLACK_CODE,
        SlackWorkspace("T0VERIFY", "Verification", "verification"),
        SlackMember("U0VERIFY", ADDRESS, real_name="Verification User"),
        challenge=None,
    )
    return vendors


def _token_requests(vendors: _Vendors) -> list[dict[str, object]]:
    """Each token request the engine sent, never its secret."""
    exchanges: list[dict[str, object]] = [
        {
            "url": str(each.url),
            "grant_type": each.form.get("grant_type"),
            "client_id": each.form.get("client_id"),
            "redirect_uri": each.form.get("redirect_uri"),
            "sent_a_secret": "client_secret" in each.form,
        }
        for each in [*vendors.google.requests, *vendors.microsoft.requests]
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
    linear_forms = (
        dict(parse_qsl(each.content.decode()))
        for each in vendors.linear.requests
        if each.url.path == "/oauth/token"
    )
    exchanges += [
        {
            "url": "https://api.linear.app/oauth/token",
            "grant_type": form.get("grant_type"),
            "client_id": form.get("client_id"),
            "redirect_uri": form.get("redirect_uri"),
            "sent_a_secret": "client_secret" in form,
            "sent_a_verifier": bool(form.get("code_verifier")),
        }
        for form in linear_forms
    ]
    return exchanges


def _verification_routes(app: FastAPI, vendors: _Vendors, keys: dict[str, str]) -> None:
    """What GitHub answers next, said by the driver, and the evidence."""

    @app.post("/verification/github")
    async def github_says(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        said = str((await request.json()).get("said", ""))
        if said not in ("token", "expired_token", "access_denied", "slow_down"):
            return JSONResponse({"error": "say token, expired_token or access_denied"}, 400)
        vendors.github.device_answers[:] = [said]
        return JSONResponse({"next": said})

    @app.get("/verification/evidence")
    async def evidence(request: Request):
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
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
                    "linear": BUILT_IN["LINEAR_DESKTOP_CLIENT_ID"],
                    "github": BUILT_IN["ATLAS_GITHUB_DESKTOP_CLIENT_ID"],
                },
                "token_requests": _token_requests(vendors),
                "github_code_requests": [
                    {key: value for key, value in form.items() if key != "device_code"}
                    | {"sent_a_secret": "client_secret" in form}
                    for form in vendors.github.device_requests
                ],
                "keys": keys,
            }
        )


def app_factory(offered: bool = False):
    home = paths.atlas_home().resolve()
    verify = Path(__file__).resolve().parents[3] / ".verify"
    if home.name != "home" or home.parent.parent != verify:
        raise ValueError("This fixture requires a driver-owned throwaway profile.")
    if not offered:
        os.environ.update(BUILT_IN)
    vendors = _vendors()
    keys = {
        "linear": LINEAR_KEY,
        "github": vendors.github.personal_token(),
        "figma": FIGMA_TOKEN,
        "pipedrive": vendors.pipedrive.api_token(MAYA_IN_PIPEDRIVE),
        "notion": NOTION_SECRET,
    }
    blocked = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(503)))

    def reaching() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=vendors)

    # Figma, Pipedrive and Notion set up for their keys alone, as a key file with no client of
    # Esoteria's leaves them.
    keyed = (figma_app("", ""), pipedrive_app("", ""), notion_app("", ""))
    app = create_app(
        openai=scripted_model().client(),
        providers=Providers(
            *(Provider(each, reaching()) for each in keyed),
            public_http=blocked,
            own_app_http=reaching,
        ),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )
    _verification_routes(app, vendors, keys)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--offered", action="store_true")
    args = parser.parse_args()
    uvicorn.run(app_factory(args.offered), host=args.host, port=args.port, access_log=False)
