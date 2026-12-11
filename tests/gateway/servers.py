"""The gateway under test: a registry, the Accounts store and the fake profiles behind them."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from atlas.gateway.accounts import Accounts
from atlas.gateway.gateway import GatewayOptions, create_gateway
from atlas.gateway.openid import Provider
from atlas.gateway.settings import Settings
from atlas.gateway.slack_alerts import slack_alert
from atlas.gateway.stripe import Stripe
from atlas.gateway.stripe_events import Billing
from tests.fakes.fake_billing_stripe import PRICE, SECRET_KEY, WEBHOOK_SECRET, FakeBillingStripe
from tests.fakes.fake_openid import GOOGLE_DISCOVERY, MICROSOFT_DISCOVERY, FakeIssuers
from tests.fakes.fake_profile import FakeProfile
from tests.waits import until

# Where Caddy serves the website in these tests.
WEBSITE = "https://atlas.esoteria.ai"


@dataclass
class Server:
    """`now` is the throttle's clock and the refused-key lines'; `wall` the Accounts' (Device
    expiry), in epoch seconds."""

    registry: Path
    accounts_file: Path
    sockets: Path
    profiles: dict[str, FakeProfile]
    now: list[float]
    wall: list[float]
    issuers: FakeIssuers = field(default_factory=FakeIssuers)
    # What Esoteria's Slack webhook was sent, each a JSON body; None: no webhook set up.
    slack: list[str] = field(default_factory=list[str])
    slack_webhook: str | None = "https://hooks.slack.com/services/T0/B0/x"
    # Where the website's build is; none built unless a test gives one.
    website_root: Path | None = None
    stripe: FakeBillingStripe = field(default_factory=FakeBillingStripe)
    # How many users' Atlases this server holds.
    most_reps: int = 6
    # Where the desktop app's releases are served; none published unless a test says.
    downloads: str | None = None
    # Esoteria's Stripe publishable key, which turns the card box on; none unless a test says.
    publishable_key: str | None = None
    # The Own-key plan's Stripe Price, which offers that Plan; not offered unless a test says.
    own_key_price: str | None = None

    def gateway(self) -> TestClient:
        return TestClient(self._app())

    def website(self) -> TestClient:
        """A browser at the website: https, as Caddy names it to the gateway, cookies kept."""
        return TestClient(
            self._app(),
            base_url=WEBSITE,
            headers={"X-Forwarded-Host": "atlas.esoteria.ai", "X-Forwarded-Proto": "https"},
            follow_redirects=False,
        )

    def _app(self):
        return create_gateway(
            self.registry,
            self.sockets,
            self.accounts_file,
            GatewayOptions(
                clock=lambda: self.now[0],
                wall_clock=lambda: self.wall[0],
                providers={
                    "google": Provider("google", "google-client", "fake-secret", GOOGLE_DISCOVERY),
                    "microsoft": Provider(
                        "microsoft", "microsoft-client", "fake-secret", MICROSOFT_DISCOVERY
                    ),
                },
                internet=httpx.MockTransport(self._internet),
                website=self.website_root or self.accounts_file.parent / "no-website",
                billing=Billing(
                    Stripe(SECRET_KEY, httpx.MockTransport(self._internet)),
                    WEBHOOK_SECRET,
                    lambda: Settings(
                        PRICE,
                        self.most_reps,
                        self.downloads,
                        self.publishable_key,
                        own_key_price=self.own_key_price,
                    ),
                    slack_alert(self.slack_webhook, httpx.MockTransport(self._internet)),
                ),
            ),
        )

    def _internet(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.stripe.com":
            return self.stripe.handle(request)
        if request.url.host == "hooks.slack.com":
            self.slack.append(request.content.decode())
            return httpx.Response(200, text="ok")
        return self.issuers.transport.handle_request(request)

    def accounts(self) -> Accounts:
        """The store as profilectl opens it, on the same clock as the gateway's."""
        return Accounts(self.accounts_file, now=lambda: self.wall[0])

    def user(self, profile: str, email: str | None = None) -> str:
        """`profile`'s Account (with `email`, or none yet), its token held for the gateway and a
        Free plan with no end, as profilectl leaves an existing user; the Account's id."""
        accounts = self.accounts()
        accounts.set_profile_token(profile, f"{profile}-token")
        account = accounts.account_of_profile(profile) or accounts.make_account(
            email, profile=profile
        )
        accounts.plans.give_free(account.id, None)
        return account.id

    def register(self, tokens: dict[str, str]) -> None:
        """Write the registry the way profilectl does: name -> SHA-256 of the token."""
        entries = {
            name: {"token_sha256": hashlib.sha256(token.encode()).hexdigest()}
            for name, token in tokens.items()
        }
        self.write_registry(entries)

    def write_registry(self, entries: dict[str, dict[str, str]]) -> None:
        staged = self.registry.with_suffix(".tmp")
        staged.write_text(json.dumps({"profiles": entries}))
        staged.replace(self.registry)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def account_id(accounts: Accounts, profile: str) -> str:
    """The id of `profile`'s Account, made with a Free plan with no end if it has none yet (as
    profilectl leaves an existing user). The profile needs its token set."""
    held = accounts.account_of_profile(profile)
    if held is not None:
        return held.id
    made = accounts.make_account(None, profile=profile)
    accounts.plans.give_free(made.id, None)
    return made.id


def eventually(check: Callable[[], bool]) -> bool:
    """Whether `check` comes true within `HANG_GUARD`, as what a profile heard lands in its
    own thread."""
    try:
        return bool(until(check))
    except AssertionError:
        return False
