"""Browser return pages and admin-gate refusals for OAuth connector sign-ins."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from atlas import sign_in_return
from atlas.integrations import microsoft, navan
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider
from atlas.sign_in_return import ActionLink, Detail, Page, SignInClient
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.sign_in_flows import SignInFlow

# What Google answers when a Workspace admin hasn't allowed Atlas, and where they allow it.
_WORKSPACE_BLOCKS = frozenset({"admin_policy_enforced", "org_internal", "disallowed_useragent"})
_WORKSPACE_ADMIN = "https://admin.google.com/ac/owl/list?tab=configuredApps"


@dataclass(frozen=True)
class _AdminGate:
    # Whether the refusal (error, error_description) is this one.
    refuses: Callable[[str, str], bool]
    text: str
    # The admin's page, from the app, the sign-in's return address and a fresh state.
    link: Callable[[OAuthApp, str, str], str]
    # Labeled button text for `link`.
    action_label: str
    # Whether the user is also shown the provider's own words.
    quotes: bool = False
    # What the user is told for a plain `access_denied`, where the provider sends the same for a
    # request to the admin as for a no (Microsoft's AADSTS65004); else that they said no.
    declined: str | None = None

    def said(self, name: str, description: str) -> str:
        if self.quotes and description:
            return f"{self.text} {name} said: “{description}”"
        return self.text


_ADMIN_GATES = {
    "google": _AdminGate(
        lambda error, _: error in _WORKSPACE_BLOCKS,
        "Not connected: your company's Google Workspace admin needs to allow Atlas first, under"
        " Security, API controls, in their Admin console. Once they have, connect again from"
        " Atlas.",
        lambda app, redirect_uri, state: _WORKSPACE_ADMIN,
        action_label="Open Google Admin console",
    ),
    "microsoft": _AdminGate(
        microsoft.needs_admin,
        "Not connected: your company's IT admin needs to approve Atlas first. Send them this"
        " link; once they approve, connect again from Atlas.",
        lambda app, redirect_uri, state: microsoft.admin_consent_url(
            app.client_id, redirect_uri, state
        ),
        action_label="Open admin approval link",
        declined="Not connected: you said no on Microsoft's page or asked your IT admin to approve"
        " Atlas. If you asked, press Connect again once they have.",
    ),
    "navan": _AdminGate(
        navan.needs_admin,
        "Not connected: your company signs in to Navan through single sign-on, so a Navan admin"
        " must switch on MCP first, under Company, then Integrations, in Navan's admin. Send them"
        " this link; once they have, connect again from Atlas.",
        lambda app, redirect_uri, state: navan.ADMIN_PAGE,
        action_label="Open Navan admin",
        quotes=True,
    ),
}


@dataclass(frozen=True)
class ProviderRefusal:
    """The error code and description a provider sent back instead of an authorization code."""

    error: str
    description: str


@dataclass(frozen=True)
class Refusal:
    """A sign-in refusal's recorded problem text, optional admin approval link, and browser page."""

    text: str
    admin_link: str | None
    page: Page


def error_page(
    provider: str,
    status: int,
    heading: str,
    text: str,
    *,
    return_href: str | None = None,
) -> Page:
    """An error return page for `provider`, keeping the error message verbatim."""
    name = PROVIDER_NAMES.get(provider, provider)
    return Page(
        status,
        heading,
        text,
        kind="error",
        eyebrow="Not connected",
        provider=provider,
        provider_name=name,
        return_href=return_href,
        hint="You can close this tab.",
    )


def connected_page(
    flow: SignInFlow,
    described: str,
    allowed: list[str],
    unticked: list[str],
) -> Page:
    """A connected or partially-connected browser return page for `flow`."""
    name = PROVIDER_NAMES.get(flow.provider, flow.provider)
    text = (
        f"{described} is connected to your colleague's Atlas. You can close this page."
        if flow.admin_link
        else f"{described} is connected. You can go back to Atlas."
    )
    callout_text = (
        f"You didn't tick {', '.join(unticked)}, so Atlas can't use them; connect again"
        " and tick them if you want it to."
        if unticked
        else ""
    )
    return Page(
        200,
        f"{name} is ready",
        text,
        kind="partial" if unticked else "connected",
        eyebrow="Connected with partial access" if unticked else "Connected",
        provider=flow.provider,
        provider_name=name,
        account=described,
        granted=tuple(allowed),
        missing=tuple(unticked),
        callout_title="Some permissions were not granted" if unticked else "",
        callout_text=callout_text,
        return_href=return_href_for(flow.client, admin_link=flow.admin_link),
        hint="" if flow.admin_link else "You can close this tab.",
    )


def refused_page(
    flow: SignInFlow,
    provider: Provider,
    refused: ProviderRefusal,
    *,
    profile: str,
    now: datetime,
) -> Refusal:
    """Classify a provider refusal into an admin-approval warning page or an error page."""
    name = PROVIDER_NAMES.get(flow.provider, flow.provider)
    return_href = return_href_for(flow.client, admin_link=flow.admin_link)
    if flow.provider == "microsoft":
        diagnosis = microsoft.diagnose(refused.error, refused.description)
        if diagnosis is not None:
            if diagnosis.needs_admin_consent:
                state = sign_in_return.mint_state(profile)
                link = microsoft.admin_consent_url(
                    provider.app.client_id,
                    flow.redirect_uri,
                    state,
                    scope_set=flow.settings.get("scope_set"),
                )
                details = [Detail("Connector", name)]
                if provider.app.client_id:
                    details.append(Detail("Entra App ID", provider.app.client_id))
                details.append(
                    Detail("Error code", _error_code(refused.error, refused.description))
                )
                details.append(
                    Detail("Time (UTC)", now.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC"))
                )
                page = Page(
                    200,
                    f"{name} needs admin approval",
                    diagnosis.summary,
                    link,
                    kind="warning",
                    eyebrow="Not connected",
                    provider=flow.provider,
                    provider_name=name,
                    callout_title="Details for your IT admin",
                    details=tuple(details),
                    action=ActionLink("Open admin approval link", link),
                    return_href=return_href,
                    hint="You can close this tab.",
                )
                return Refusal(diagnosis.summary, link, page)
            return Refusal(
                diagnosis.summary,
                None,
                error_page(
                    flow.provider,
                    200,
                    f"{name} couldn't connect",
                    diagnosis.summary,
                    return_href=return_href,
                ),
            )
    gate = _ADMIN_GATES.get(flow.provider)
    if gate is not None and gate.refuses(refused.error, refused.description):
        state = sign_in_return.mint_state(profile)
        link = gate.link(provider.app, flow.redirect_uri, state)
        text = gate.said(name, refused.description)
        details = [Detail("Connector", name)]
        if flow.provider == "microsoft" and provider.app.client_id:
            details.append(Detail("Entra App ID", provider.app.client_id))
        details.append(Detail("Error code", _error_code(refused.error, refused.description)))
        details.append(Detail("Time (UTC)", now.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")))
        page = Page(
            200,
            f"{name} needs admin approval",
            text,
            link,
            kind="warning",
            eyebrow="Not connected",
            provider=flow.provider,
            provider_name=name,
            callout_title="Details for your IT admin",
            details=tuple(details),
            action=ActionLink(gate.action_label, link),
            return_href=return_href,
            hint="You can close this tab.",
        )
        return Refusal(text, link, page)
    if refused.error == "access_denied":
        text = (gate.declined if gate is not None else None) or (
            f"Not connected: you said no on {name}'s page. You can connect from Atlas any time."
        )
        heading = f"{name} sign-in cancelled"
    else:
        text = f"Not connected: {name} refused ({refused.error}). Try again from Atlas."
        heading = f"{name} couldn't connect"
    return Refusal(
        text, None, error_page(flow.provider, 200, heading, text, return_href=return_href)
    )


def return_href_for(client: SignInClient, *, admin_link: str | None = None) -> str:
    """Return target for a sign-in callback page: empty for an admin link, `atlas://connectors`
    for desktop, `/app` for self-hosted web when its bundle is built, and `/` for the website."""
    if admin_link is not None:
        return ""
    match client:
        case "desktop":
            return sign_in_return.DESKTOP_RETURN_HREF
        case "web":
            from atlas.api import self_hosted_web

            return self_hosted_web.APP_PATH if self_hosted_web.web_dist_dir() is not None else ""
        case "website":
            return "/"


def _error_code(error: str, error_description: str) -> str:
    match = re.search(r"\bAADSTS\d+\b", error_description)
    return match[0] if match else error
