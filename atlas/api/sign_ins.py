"""Connecting an account: the consent link (`connection.start`) and the browser's return to
`GET /oauth/callback`, which stores the connection and its tokens; the Rolodex's first fill starts
once any connection exists (`atlas.api.rolodex_reading`).

A link is good once, for 10 minutes, and only in the process that made it: its flow (provider,
PKCE verifier) is held in memory under its routing state, and taken out before the code is
exchanged, so a replay dies even when the exchange fails. A restart forgets every flow; their
links then say to start again. The return carries no rep token: the state, which this process
handed out once, is what authenticates it (`atlas.sign_in_return`). A sign-in an admin link
started (`atlas.api.admin_links`) connects only while no other sign-in from that link has, and the
connection records who signed in.

Each provider's own way of signing in (its consent page and code exchange: standard OAuth with
PKCE for Google, Microsoft and Salesforce, Slack's, HubSpot's and Pipedrive's own for them, the
MCP way for Apollo and each app of the apps table that signs in through its MCP server, whose
first sign-in registers the profile there) and whose account the sign-in's tokens are come from
`atlas.integrations.providers`, so nothing here asks which provider it is. A company the return
names beside the code (Intuit's `realmId`) goes with the tokens to that lookup.

An app of the apps table switched off, or a finance provider the profile switched off, is refused
before anything reaches it. An app at the rep's own address (n8n, ActiveCampaign) is given that
address before its sign-in (`settings`, its setting asked before sign-in): refused in the rep's
words, nothing sent, unless it is https on a public host (`atlas.integrations.public_address`),
and its page then names the one host the desktop opens for it (`Started.sign_in_host`). The
connection keeps the address as its setting.

When the provider says the rep's company must allow Atlas first (Google Workspace's admin,
Microsoft's IT admin approving it, or a Navan admin switching MCP on for a company on single
sign-on, quoting Navan's words), the page and Settings (`problem`) say so with the link the
admin does it at; a Microsoft admin's own return lands here too and is thanked. An account the
provider won't let connect at all (a Salesforce org whose plan has no API access) is refused with
the provider's words for the rep, and nothing is stored.

Through a desktop app of Esoteria's that signs in by code (GitHub's, `DeviceFlow`), nothing comes
back: the start answers the code the user types on the vendor's page, and the engine asks the
vendor, as often as it says, until they have entered it, the code runs out or they say no
(`DeviceSignIn`). A new start for the provider stops asking about the last code.
"""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

from atlas import sign_in_return
from atlas.api.contracts.connections import ConnectionStartResult, DeviceCodeView
from atlas.apps import ApiRoute, address_asked, app_named, switched_off
from atlas.config import finance_switched_on
from atlas.integrations import device_flow, microsoft, navan, oauth
from atlas.integrations.keys import KeyRefused
from atlas.integrations.mcp_apps import AddressRefused, own_address
from atlas.integrations.mcp_sign_in import forget_registrations
from atlas.integrations.oauth import Account, OAuthApp
from atlas.integrations.providers import (
    Provider,
    Providers,
    account,
    consent_url,
    exchange_code,
    own_token,
    products,
)
from atlas.integrations.public_address import NotPublic, host_refusal
from atlas.integrations.tokens import CredentialsShut, Tokens, save_tokens
from atlas.native_connectors import DeviceFlow, Loopback, ReturnThrough
from atlas.one_off_tasks import OneOffTasks
from atlas.sign_in_return import Page, SignInReturn
from atlas.store.admin_links import use_admin_link
from atlas.store.connections import (
    PROVIDER_NAMES,
    Connection,
    list_connections,
    save_connection,
    save_settings,
)
from atlas.store.db import transaction

# The providers whose consent page takes the account to sign in as (`login_hint`).
_HINTED = frozenset({"google", "microsoft"})

logger = logging.getLogger(__name__)

CALLBACK_PATH = sign_in_return.PATH
_LINK_SECONDS = 600.0
# What Google answers when a Workspace admin hasn't allowed Atlas, and where they allow it.
_WORKSPACE_BLOCKS = frozenset({"admin_policy_enforced", "org_internal", "disallowed_useragent"})
_WORKSPACE_ADMIN = "https://admin.google.com/ac/owl/list?tab=configuredApps"


@dataclass(frozen=True)
class _AdminGate:
    """How a provider refuses a sign-in its company's admin must allow first, what the rep is
    told, and where the admin allows it."""

    # Whether the refusal (error, error_description) is this one.
    refuses: Callable[[str, str], bool]
    text: str
    # The admin's page, from the app, the sign-in's return address and a fresh state.
    link: Callable[[OAuthApp, str, str], str]
    # Whether the rep is also shown the provider's own words.
    quotes: bool = False
    # What the user is told for a plain `access_denied`, where the provider sends the same for a
    # request to the admin as for a no (Microsoft's AADSTS65004); else that they said no.
    declined: str | None = None

    def said(self, name: str, description: str) -> str:
        """What the rep is told: `text`, then the provider's words when it quotes them."""
        if self.quotes and description:
            return f"{self.text} {name} said: “{description}”"
        return self.text


# Each provider whose company admin can hold a sign-in back.
_ADMIN_GATES = {
    "google": _AdminGate(
        lambda error, _: error in _WORKSPACE_BLOCKS,
        "Not connected: your company's Google Workspace admin needs to allow Atlas first, under"
        " Security, API controls, in their Admin console. Once they have, connect again from"
        " Atlas.",
        lambda app, redirect_uri, state: _WORKSPACE_ADMIN,
    ),
    "microsoft": _AdminGate(
        microsoft.needs_admin,
        "Not connected: your company's IT admin needs to approve Atlas first. Send them this"
        " link; once they approve, connect again from Atlas.",
        lambda app, redirect_uri, state: microsoft.admin_consent_url(
            app.client_id, redirect_uri, state
        ),
        declined="Not connected: you said no on Microsoft's page or asked your IT admin to approve"
        " Atlas. If you asked, press Connect again once they have.",
    ),
    "navan": _AdminGate(
        navan.needs_admin,
        "Not connected: your company signs in to Navan through single sign-on, so a Navan admin"
        " must switch on MCP first, under Company, then Integrations, in Navan's admin. Send them"
        " this link; once they have, connect again from Atlas.",
        lambda app, redirect_uri, state: navan.ADMIN_PAGE,
        quotes=True,
    ),
}


class NotSetUp(Exception):
    """This server doesn't offer the provider: it has no OAuth client for it, or it is an app
    switched off. Says which in the rep's words."""


class CantStart(Exception):
    """The provider refused or didn't answer before its consent page could be made: Apollo, or
    an app signing in through its MCP server, registering the profile."""


class Refused(Exception):
    """What the rep gave before the sign-in won't do: an app at their own address without it, or
    at one Atlas won't reach, or settings an app doesn't ask. Says why in their words."""


@dataclass(frozen=True)
class Started:
    """A sign-in started: the consent page the rep's browser opens, and, for an app at the rep's
    own address, the host that page is on, which the desktop opens for this sign-in alone."""

    url: str
    sign_in_host: str | None = None
    # The code the user types at `url`, for a sign-in by code; None for any other.
    device: device_flow.DeviceCode | None = None

    def result(self) -> ConnectionStartResult:
        """As `connection.start` answers it."""
        code = self.device
        device = (
            DeviceCodeView(user_code=code.user_code, expires_at=code.expires_at) if code else None
        )
        return ConnectionStartResult(url=self.url, sign_in_host=self.sign_in_host, device=device)


# Where a sign-in by code stands: waiting for the user to enter the code, then once and for good
# connected, run out or refused.
type DeviceState = Literal["waiting", "connected", "expired", "refused"]


@dataclass
class DeviceSignIn:
    """A sign-in by code: the code the user was shown, and where it stands."""

    provider: str
    code: device_flow.DeviceCode
    state: DeviceState = "waiting"


@dataclass(frozen=True)
class SignInProblem:
    """Why the rep's last sign-in didn't connect, in their words; `admin_link` when their
    company's IT admin must approve Atlas first."""

    provider: str
    text: str
    admin_link: str | None = None


@dataclass(frozen=True)
class Returned:
    """What the provider sent the rep's browser back with."""

    code: str = ""
    state: str = ""
    error: str = ""
    error_description: str = ""
    # Microsoft's admin consent: an IT admin approved Atlas for their company.
    admin_consent: str = ""
    # The company the sign-in was for, where the provider names it beside the code (Intuit's
    # `realmId`); kept with the tokens, so whose account they are can be read in it.
    company: str = ""


@dataclass(frozen=True)
class _Flow:
    provider: str
    verifier: str
    redirect_uri: str
    started_at: float
    # The rep's own address, for an app at it, and the settings the connection keeps.
    at: str | None = None
    settings: dict[str, str] = field(default_factory=dict[str, str])
    # The SHA-256 of the admin link that started it; None for the rep's own sign-in.
    admin_link: str | None = None


class SignIns:
    """The sign-ins this process has started and not yet seen come back."""

    def __init__(
        self,
        database: sqlite3.Connection,
        providers: Providers,
        *,
        profile: str,
        clock: Callable[[], datetime],
        on_connected: Callable[[str], None] = lambda _connection_id: None,
        one_offs: OneOffTasks | None = None,
    ) -> None:
        self._database = database
        self._one_offs = one_offs or OneOffTasks()
        # The sign-in by code each provider was last started with.
        self._by_code: dict[str, DeviceSignIn] = {}
        self._on_connected = on_connected
        self._providers = providers
        self._profile = profile
        self._clock = clock
        self._flows: dict[str, _Flow] = {}
        self.custom_finish: Callable[[Returned], Awaitable[Page | None]] | None = None
        # The last sign-in that didn't connect, until the next one starts.
        self.problem: SignInProblem | None = None

    async def start(
        self,
        provider_name: str,
        back: SignInReturn,
        settings: Mapping[str, str] | None = None,
        *,
        admin_link: str | None = None,
        login_hint: str | None = None,
    ) -> Started:
        """The consent page for a new sign-in with `provider_name` coming `back` (Apollo's
        registers the profile with Apollo first, at its first sign-in from this return address;
        one coming back through Esoteria's https page has its state carry the engine's port),
        given the `settings` its connector asks before it (an app at the user's own address: that
        address), started by the user or by the admin link whose SHA-256 is `admin_link`; Google
        and Microsoft are told `login_hint`, the account to sign in as. Raises NotSetUp
        (also for a finance provider the profile switched off), Refused (nothing sent; also for a
        registration this Vault key can't open while a connection needs it), or CantStart when the
        provider refused or didn't answer."""
        not_offered = switched_off(provider_name)
        if not_offered is not None:
            raise NotSetUp(not_offered)
        provider = self._providers.get(provider_name)
        name = PROVIDER_NAMES.get(provider_name, provider_name)
        if provider is None or not self._providers.signs_in(provider_name):
            raise NotSetUp(f"{name} isn't set up on this Atlas server yet.")
        if not finance_switched_on(provider_name):
            raise NotSetUp(f"{name} isn't switched on for this Atlas.")
        at, kept = _asked_first(provider_name, name, settings or {})
        self._forget_expired()
        self.problem = None
        built_in = self._providers.built_in(provider_name)
        through_it = self._providers.client_source(provider_name) == "built_in"
        if through_it and built_in is not None and isinstance(built_in.returns, DeviceFlow):
            return await self._start_by_code(provider_name, provider, built_in.returns)
        state = sign_in_return.mint_state(self._profile, back.port)
        challenge = oauth.pkce()
        redirect_uri = back.address
        try:
            url = await self._consent_url(
                provider,
                redirect_uri=redirect_uri,
                state=state,
                challenge=challenge.challenge,
                at=at,
            )
        except NotPublic as inside:
            raise Refused(f"Atlas can't sign in to {name} at {at}: {inside}") from inside
        except CredentialsShut as shut:
            raise Refused(str(shut)) from shut
        except oauth.OAuthError as refused:
            logger.warning("%s refused to register Atlas: %s", provider_name, refused.error)
            raise CantStart(f"{name} refused to let Atlas sign in ({refused.error}).") from refused
        except httpx.HTTPError as error:
            logger.warning("%s didn't answer a sign-in's start: %s", provider_name, error)
            raise CantStart(
                f"{name} didn't answer, so Atlas can't open its page. Try again."
            ) from error
        if login_hint and provider_name in _HINTED:
            url = f"{url}&{urlencode({'login_hint': login_hint})}"
        entry = app_named(provider_name)
        host = _page_host(name, url) if entry and address_asked(entry) is not None else None
        self._flows[state] = _Flow(
            provider_name,
            challenge.verifier,
            redirect_uri,
            self._now(),
            at,
            kept,
            admin_link,
        )
        return Started(url, host)

    async def _consent_url(
        self, provider: Provider, *, redirect_uri: str, state: str, challenge: str, at: str | None
    ) -> str:
        """The provider's consent page. A sign-in registration this Vault key can't open is made
        again when no connection of the provider is left to need it, as removing the last one
        deletes it (`remove_connection`); with one left, the user chooses (CredentialsShut)."""

        async def asked() -> str:
            return await consent_url(
                provider, redirect_uri=redirect_uri, state=state, challenge=challenge, at=at
            )

        try:
            return await asked()
        except CredentialsShut:
            name = provider.app.provider
            if any(each.provider == name for each in list_connections(self._database)):
                raise
        forget_registrations(name)
        return await asked()

    async def _start_by_code(self, name: str, provider: Provider, flow: DeviceFlow) -> Started:
        """A code from the vendor for the user to enter, and the engine asking about it beside
        the request. Raises CantStart when the vendor refused or didn't answer."""
        said = PROVIDER_NAMES.get(name, name)
        try:
            code = await device_flow.start(
                provider.app,
                provider.http,
                code_url=flow.code_url,
                scopes=flow.scopes,
                now=self._now(),
            )
        except oauth.OAuthError as refused:
            logger.warning("%s refused a code to sign in with: %s", name, refused.error)
            raise CantStart(f"{said} refused to let Atlas sign in ({refused.error}).") from refused
        except httpx.HTTPError as error:
            logger.warning("%s didn't answer a sign-in's start: %s", name, error)
            raise CantStart(f"{said} didn't answer, so Atlas can't sign in. Try again.") from error
        sign_in = self._by_code[name] = DeviceSignIn(name, code)
        self._one_offs.spawn("device_sign_in", self._follow(sign_in, provider))
        return Started(code.verification_uri, device=code)

    async def _follow(self, sign_in: DeviceSignIn, provider: Provider) -> None:
        """Ask the vendor about `sign_in`'s code until it ends, waiting between asks as long as
        the vendor says, while it is still the provider's last; a vendor that doesn't answer is
        asked again after the wait. Once it gave tokens the code is spent, so only whose they
        are is asked again, until the code would have run out."""
        code, wait = sign_in.code, sign_in.code.interval
        given: Tokens | None = None
        while True:
            await self._providers.wait(wait)
            if self._by_code.get(sign_in.provider) is not sign_in:
                return
            if self._now() >= code.expires_at:
                return self._ended(sign_in, device_flow.Ended("expired", "expired_token"))
            try:
                if given is None:
                    answer = await device_flow.ask(provider.app, provider.http, code, interval=wait)
                    match answer:
                        case device_flow.Pending(interval):
                            wait = interval
                            continue
                        case device_flow.Ended():
                            return self._ended(sign_in, answer)
                        case Tokens():
                            given = answer
                signed_in = await account(provider, given)
                connection = self._keep(sign_in.provider, signed_in, given, admin_link=False)
                sign_in.state = "connected"
                return self._connected(connection.id, sign_in.provider, signed_in)
            except (httpx.HTTPError, oauth.OAuthError) as error:
                logger.warning("%s didn't answer about a code: %s", sign_in.provider, error)

    def _ended(self, sign_in: DeviceSignIn, ended: device_flow.Ended) -> None:
        name = PROVIDER_NAMES.get(sign_in.provider, sign_in.provider)
        logger.info("a %s sign-in by code ended unconnected: %s", sign_in.provider, ended.error)
        sign_in.state = ended.why
        match ended.why, ended.error:
            case "expired", _:
                text = (
                    f"Not connected: the code ran out before it was entered on {name}. Press"
                    " Connect for a new one."
                )
            case "refused", "access_denied":
                text = (
                    f"Not connected: you said no on {name}'s page. You can connect from Atlas any"
                    " time."
                )
            case _:
                text = f"Not connected: {name} refused ({ended.error}). Try again from Atlas."
        self.problem = SignInProblem(sign_in.provider, text)

    async def finish(self, returned: Returned) -> Page:
        """Connect the account the browser came back with; the page to show either way."""
        if self.custom_finish:
            custom_page = await self.custom_finish(returned)
            if custom_page is not None:
                return custom_page
        if returned.admin_consent.lower() == "true":
            # Microsoft's refusal comes back with admin_consent=True too, beside its error.
            return sign_in_return.NOT_APPROVED if returned.error else sign_in_return.APPROVED
        self._forget_expired()
        flow = self._flows.pop(returned.state, None)
        provider = self._providers.get(flow.provider) if flow is not None else None
        if flow is None or provider is None:
            return sign_in_return.EXPIRED
        if returned.error:
            logger.info("a %s sign-in came back without consent: %s", flow.provider, returned.error)
            return self._refused(flow, provider, returned)
        if not returned.code:
            return sign_in_return.EXPIRED
        try:
            tokens = await exchange_code(
                provider,
                code=returned.code,
                verifier=flow.verifier,
                redirect_uri=flow.redirect_uri,
                now=self._now(),
                at=flow.at,
            )
            if flow.provider == "quickbooks" and returned.company:
                tokens = replace(tokens, company=returned.company)
            if flow.provider in {"zoho_desk", "zoho_books"}:
                tokens = replace(tokens, organization=flow.settings["organization"])
            signed_in = await account(provider, tokens)
        except oauth.AccountRefused as refused:
            logger.info("a %s account can't connect: %s", flow.provider, refused.error)
            self.problem = SignInProblem(flow.provider, refused.words)
            return Page(200, "Not connected", refused.words)
        except oauth.OAuthError as refused:
            logger.warning("connecting a %s account failed: %s", flow.provider, refused.error)
            return sign_in_return.EXPIRED
        except httpx.HTTPError as error:
            logger.warning("%s didn't answer a sign-in's return: %s", flow.provider, error)
            name = PROVIDER_NAMES.get(flow.provider, flow.provider)
            words = f"{name} didn't answer, so Atlas couldn't connect it. Start again from Atlas."
            self.problem = SignInProblem(flow.provider, words)
            return Page(502, "Not connected", words)
        try:
            with transaction(self._database):
                if flow.admin_link is not None and not use_admin_link(
                    self._database, flow.admin_link, now=self._now()
                ):
                    # Another sign-in from the same admin link connected first.
                    return sign_in_return.EXPIRED
                connection = self._keep(
                    flow.provider, signed_in, tokens, admin_link=flow.admin_link is not None
                )
        except CredentialsShut as shut:
            self.problem = SignInProblem(flow.provider, str(shut))
            return Page(200, "Not connected", str(shut))
        if flow.settings:
            connection = save_settings(self._database, connection.id, flow.settings) or connection
        self.problem = None
        self._connected(connection.id, flow.provider, signed_in)
        allowed = products(flow.provider, tokens.scopes)
        unticked = [p for p in products(flow.provider, provider.app.scopes) if p not in allowed]
        text = f"{connection.described} is connected. You can go back to Atlas."
        if flow.admin_link:
            text = (
                f"{connection.described} is connected to your colleague's Atlas. You can close"
                " this page."
            )
        if unticked:
            text += (
                f" You didn't tick {', '.join(unticked)}, so Atlas can't use them; connect again"
                " and tick them if you want it to."
            )
        return Page(200, "Connected", text)

    async def connect_token(self, provider_name: str, token: str) -> Connection:
        """Connect the account whose token the user's own app with `provider_name` showed, where
        its sign-in can't return here (Slack's User OAuth Token), as a sign-in connects it: the
        same account again updates its connection. Raises NotSetUp where no such app is offered,
        Refused in the user's words (nothing sent when it isn't one; the provider's reason when
        it refuses it), CantStart when the provider didn't answer."""
        name = PROVIDER_NAMES.get(provider_name, provider_name)
        steps = self._providers.own_app_steps(provider_name)
        pasted = steps.token if steps is not None else None
        provider = self._providers.get(provider_name) if pasted is not None else None
        if pasted is None or provider is None:
            raise NotSetUp(f"{name} takes no pasted token on this Atlas.")
        if not token.startswith(pasted.prefix) or token == pasted.prefix:
            raise Refused(
                f"Paste your app's {pasted.name}, the one that starts {pasted.prefix}, from its"
                " OAuth & Permissions page."
            )
        try:
            signed_in, tokens = await own_token(provider, token)
        except KeyRefused as refused:
            logger.info("a pasted %s token was refused", provider_name)
            raise Refused(str(refused)) from refused
        except httpx.HTTPError as error:
            logger.warning("%s didn't answer a pasted token's check: %s", provider_name, error)
            raise CantStart(
                f"{name} didn't answer, so Atlas couldn't connect it. Try again."
            ) from error
        try:
            with transaction(self._database):
                connection = self._keep(provider_name, signed_in, tokens, admin_link=False)
        except CredentialsShut as shut:
            raise Refused(str(shut)) from shut
        self._connected(connection.id, provider_name, signed_in)
        return connection

    def _keep(
        self, provider_name: str, signed_in: Account, tokens: Tokens, *, admin_link: bool
    ) -> Connection:
        """The connection `signed_in` makes or updates, and its tokens kept; signed in by an admin
        through an admin link records who."""
        connection = save_connection(
            self._database,
            provider=provider_name,
            address=signed_in.address,
            name=signed_in.name,
            scopes=tokens.scopes,
            now=self._now(),
            key=signed_in.key,
            workspace=signed_in.workspace,
            crm=signed_in.crm,
            connected_by=(signed_in.address or signed_in.name) if admin_link else None,
        )
        save_tokens(connection.id, tokens)
        return connection

    def _connected(self, connection_id: str, provider_name: str, signed_in: Account) -> None:
        where = f" in workspace {signed_in.workspace.id}" if signed_in.workspace else ""
        where += f" in account {signed_in.crm.id}" if signed_in.crm else ""
        logger.info("connected a %s account%s", provider_name, where)
        self._on_connected(connection_id)

    def _refused(self, flow: _Flow, provider: Provider, returned: Returned) -> Page:
        name = PROVIDER_NAMES.get(flow.provider, flow.provider)
        gate = _ADMIN_GATES.get(flow.provider)
        if gate is not None and gate.refuses(returned.error, returned.error_description):
            state = sign_in_return.mint_state(self._profile)
            link = gate.link(provider.app, flow.redirect_uri, state)
            text = gate.said(name, returned.error_description)
            self.problem = SignInProblem(flow.provider, text, link)
            return Page(200, "Not connected", text, link)
        if returned.error == "access_denied":
            text = (gate.declined if gate is not None else None) or (
                f"Not connected: you said no on {name}'s page. You can connect from Atlas any time."
            )
        else:
            text = f"Not connected: {name} refused ({returned.error}). Try again from Atlas."
        self.problem = SignInProblem(flow.provider, text)
        return Page(200, "Not connected", text)

    def _forget_expired(self) -> None:
        oldest = self._now() - _LINK_SECONDS
        for state in [state for state, flow in self._flows.items() if flow.started_at < oldest]:
            del self._flows[state]

    def _now(self) -> float:
        return self._clock().timestamp()


def _asked_first(
    provider: str, name: str, settings: Mapping[str, str]
) -> tuple[str | None, dict[str, str]]:
    """The rep's own address, for an app at it, and the settings its connection keeps, from what
    the rep gave before the sign-in. Raises Refused when an app at the rep's own address has
    none, or one Atlas won't reach, or any other provider is given any."""
    app = app_named(provider)
    if provider == "dataverse":
        from atlas.integrations import dataverse_oauth

        try:
            return dataverse_oauth.setup(settings)
        except ValueError as error:
            raise Refused(str(error)) from error
    if app is not None and isinstance(app.route, ApiRoute) and app.route.region_bases:
        region = settings.get("region", "us")
        allowed = {s.id for s in app.settings if s.asked == "before_sign_in"}
        if set(settings) - allowed or region not in app.route.region_bases:
            raise Refused(f"Choose a listed {name} data center.")
        kept = {"region": region}
        if "organization" in allowed:
            organization = settings.get("organization", "").strip()
            if not organization.isascii() or not organization.isdecimal():
                raise Refused(f"Enter the numeric organization ID from your {name} settings.")
            kept["organization"] = organization
        return app.route.region_bases[region], kept
    asked = address_asked(app) if app is not None else None
    if app is None or asked is None:
        if settings:
            raise Refused(f"{name} asks nothing before its sign-in.")
        return None, {}
    unknown = sorted(setting for setting in settings if setting != asked.id)
    if unknown:
        raise Refused(f"Atlas doesn't ask for {', '.join(unknown)} here.")
    typed = settings.get(asked.id, "").strip()
    if not typed:
        raise Refused(f"Type your {name} address first.")
    try:
        at = own_address(app, typed)
    except AddressRefused as refused:
        raise Refused(str(refused)) from refused
    return at, {asked.id: at}


def _page_host(name: str, url: str) -> str:
    """The host of an app at the rep's own address's consent page, which the desktop opens for
    it. Raises Refused when its sign-in server sends the rep's browser to one that isn't
    public."""
    host = urlsplit(url).hostname or ""
    refusal = host_refusal(host) if host else f"{name}'s sign-in page has no host."
    if refusal is not None:
        raise Refused(f"Atlas can't open {name}'s sign-in page: {refusal}")
    return host


def return_address(
    providers: Providers, provider: str, public_url: str, relay_port: int | None = None
) -> SignInReturn:
    """Where `provider`'s sign-in comes back, by where its client comes from: through Esoteria's
    hosted app, the server's public address; through the user's own app, the engine's on
    `localhost`; through Esoteria's desktop app, the engine's port on its vendor's loopback host,
    at the root, or Esoteria's https page that sends the browser on there. `public_url` is where
    the desktop reached this engine; `relay_port`, where the app's sign-in relay listens on the
    user's computer while Atlas runs on another, comes in place of the engine's port for a desktop
    app (docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md).
    Raises Refused, relayed, at a port the desktop app isn't registered at."""
    built_in = providers.built_in(provider)
    back = f"http://127.0.0.1:{relay_port}" if relay_port else public_url
    match providers.client_source(provider), built_in.returns if built_in else None:
        case "own_app", _:
            return SignInReturn(sign_in_return.own_app_return(public_url))
        case "built_in", Loopback(ports=range() as ports) if relay_port and relay_port not in ports:
            name = PROVIDER_NAMES.get(provider, provider)
            raise Refused(
                f"{name} signs in with one click only on the computer Atlas runs on. Connect it"
                " from here with Paste a key instead."
            )
        case "built_in", Loopback(host):
            return SignInReturn(sign_in_return.loopback_return(back, host))
        case "built_in", ReturnThrough(address):
            return sign_in_return.through(back, address)
        case _:
            return SignInReturn(public_url + CALLBACK_PATH)


def add_sign_in_routes(app: FastAPI, sign_ins: SignIns) -> None:
    """The sign-in's return at `CALLBACK_PATH`, and at the root, where a sign-in through
    Esoteria's desktop app comes back (`sign_in_return.LOOPBACK_PATH`)."""

    @app.get(CALLBACK_PATH)
    @app.get(sign_in_return.LOOPBACK_PATH)
    async def callback(
        code: str = "",
        state: str = "",
        error: str = "",
        error_description: str = "",
        admin_consent: str = "",
        # Intuit's name for the company picked.
        company: str = Query("", alias="realmId"),
    ) -> HTMLResponse:
        page = await sign_ins.finish(
            Returned(code, state, error, error_description, admin_consent, company)
        )
        return HTMLResponse(page.html(), status_code=page.status)
