"""Microsoft: Atlas's OAuth client (work and personal accounts), the scopes it asks for, the
account a sign-in belongs to, and the link a company's IT admin approves Atlas with.

One sign-in asks for every Microsoft 365 product at once
(docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md). Microsoft's default consent
policy sends several of these to a company admin; the user is then told so, with the admin's link.
"""

from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from atlas.integrations.microsoft_errors import MicrosoftDiagnosis, classify
from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

GRAPH = "https://graph.microsoft.com/v1.0"
_AUTHORITY = "https://login.microsoftonline.com"
_GRAPH_SCOPE = "https://graph.microsoft.com/"

_BASE_SCOPES: tuple[str, ...] = ("openid", "profile", "email", "offline_access", "User.Read")

type MicrosoftAccountKind = Literal["common", "organizations", "consumers"]
type MicrosoftScopeMode = Literal["full", "teams_chat"]

MICROSOFT_ACCOUNT_KINDS: tuple[MicrosoftAccountKind, ...] = (
    "common",
    "organizations",
    "consumers",
)

# Each product the user sees, and the scope that gives Atlas full use of it.
PRODUCTS: tuple[tuple[str, str], ...] = (
    ("Outlook", "Mail.ReadWrite"),
    ("Calendar", "Calendars.ReadWrite"),
    ("OneDrive", "Files.ReadWrite.All"),
    ("Contacts", "Contacts.ReadWrite"),
    ("To Do", "Tasks.ReadWrite"),
    ("OneNote", "Notes.ReadWrite"),
    ("Teams", "Chat.ReadWrite"),
)

# Minimal single-app scope sets for organizations where IT blocks the full M365 consent bundle.
SINGLE_APP_SCOPES: dict[str, tuple[str, ...]] = {
    "mail": (*_BASE_SCOPES, "Mail.ReadWrite", "Mail.Send"),
    "calendar": (*_BASE_SCOPES, "Calendars.ReadWrite"),
    "files": (*_BASE_SCOPES, "Files.ReadWrite.All"),
    "teams": (*_BASE_SCOPES, "Chat.ReadWrite"),
}

MICROSOFT_SCOPES: tuple[str, ...] = (
    *_BASE_SCOPES,
    *(scope for _, scope in PRODUCTS),
    "Mail.Send",
    "People.Read",
    "Sites.Read.All",
    "ChannelMessage.Read.All",
    "OnlineMeetings.Read",
    "OnlineMeetingTranscript.Read.All",
)


MICROSOFT_TEAMS_CHAT_SCOPES: tuple[str, ...] = (
    "openid",
    "profile",
    "email",
    "offline_access",
    "User.Read",
    "Chat.ReadWrite",
)


def tenant_authority(account_kind: MicrosoftAccountKind = "common") -> str:
    """Microsoft Entra authority base URL for `common` (both), `organizations` (Work/School),
    or `consumers` (Personal)."""
    if account_kind not in MICROSOFT_ACCOUNT_KINDS:
        raise ValueError(
            f"Unknown Microsoft account kind {account_kind!r}; "
            "expected 'common', 'organizations', or 'consumers'."
        )
    return f"{_AUTHORITY}/{account_kind}"


def scopes_for(scope_mode: MicrosoftScopeMode = "full") -> tuple[str, ...]:
    """OAuth scopes for `full` (all Microsoft 365 products) or `teams_chat` (least-privilege
    Teams chat access)."""
    if scope_mode == "full":
        return MICROSOFT_SCOPES
    if scope_mode == "teams_chat":
        return MICROSOFT_TEAMS_CHAT_SCOPES
    raise ValueError(
        f"Unknown Microsoft scope mode {scope_mode!r}; expected 'full' or 'teams_chat'."
    )


def microsoft_app(
    client_id: str,
    client_secret: str,
    *,
    scope_mode: MicrosoftScopeMode = "full",
    account_kind: MicrosoftAccountKind = "common",
) -> OAuthApp:
    authority = tenant_authority(account_kind)
    return OAuthApp(
        provider="microsoft",
        name="Microsoft",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{authority}/oauth2/v2.0/authorize",
        token_url=f"{authority}/oauth2/v2.0/token",
        scopes=scopes_for(scope_mode),
        consent_params={"response_mode": "query", "prompt": "select_account"},
    )


def admin_consent_url(
    client_id: str, redirect_uri: str, state: str, scope_set: str | None = None
) -> str:
    """The page where a company's IT admin approves Atlas for everyone there."""
    scope = (
        " ".join(SINGLE_APP_SCOPES[scope_set])
        if scope_set is not None and scope_set in SINGLE_APP_SCOPES
        else f"{_GRAPH_SCOPE}.default"
    )
    query = {
        "client_id": client_id,
        "scope": scope,
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return f"{_AUTHORITY}/organizations/v2.0/adminconsent?{urlencode(query)}"


def diagnose(error: str, description: str) -> MicrosoftDiagnosis | None:
    """Classify a Microsoft Entra OAuth refusal into a structured diagnosis, if recognized."""
    return classify(error, description)


def needs_admin(error: str, description: str) -> bool:
    """Whether Microsoft refused the sign-in because the company's admin must approve Atlas."""
    diagnosis = diagnose(error, description)
    return diagnosis is not None and diagnosis.needs_admin_consent


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    bearer = {"Authorization": f"Bearer {tokens.access_token}"}
    response = await http.get(f"{GRAPH}/me", headers=bearer)
    if response.is_error:
        raise OAuthError("me_failed", f"Microsoft answered {response.status_code}.")
    me: dict[str, Any] = response.json()
    address = me.get("mail") or me.get("userPrincipalName") or ""
    return Account(str(address).lower(), str(me.get("displayName", "")))


def products(scopes: tuple[str, ...]) -> list[str]:
    """The products the granted `scopes` let Atlas use, in Atlas's order. Microsoft names Graph's
    scopes in full (https://graph.microsoft.com/Mail.ReadWrite) or short."""
    granted = {scope.removeprefix(_GRAPH_SCOPE) for scope in scopes}
    return [product for product, scope in PRODUCTS if scope in granted]
