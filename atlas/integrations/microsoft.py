"""Microsoft: Atlas's OAuth client (work and personal accounts), the scopes it asks for, the
account a sign-in belongs to, and the link a company's IT admin approves Atlas with.

One sign-in asks for every Microsoft 365 product at once
(docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md). Microsoft's default consent
policy sends several of these to a company admin; the user is then told so, with the admin's link.
"""

from typing import Any
from urllib.parse import urlencode

import httpx

from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

GRAPH = "https://graph.microsoft.com/v1.0"
_AUTHORITY = "https://login.microsoftonline.com"
_GRAPH_SCOPE = "https://graph.microsoft.com/"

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

MICROSOFT_SCOPES: tuple[str, ...] = (
    "openid",
    "profile",
    "email",
    "offline_access",
    "User.Read",
    *(scope for _, scope in PRODUCTS),
    "Mail.Send",
    "People.Read",
    "Sites.Read.All",
    "ChannelMessage.Read.All",
    "OnlineMeetings.Read",
    "OnlineMeetingTranscript.Read.All",
)


def microsoft_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="microsoft",
        name="Microsoft",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{_AUTHORITY}/common/oauth2/v2.0/authorize",
        token_url=f"{_AUTHORITY}/common/oauth2/v2.0/token",
        scopes=MICROSOFT_SCOPES,
        consent_params={"response_mode": "query", "prompt": "select_account"},
    )


def admin_consent_url(client_id: str, redirect_uri: str, state: str) -> str:
    """The page where a company's IT admin approves Atlas for everyone there."""
    query = {
        "client_id": client_id,
        "scope": f"{_GRAPH_SCOPE}.default",
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return f"{_AUTHORITY}/organizations/v2.0/adminconsent?{urlencode(query)}"


def needs_admin(error: str, description: str) -> bool:
    """Whether Microsoft refused the sign-in because the company's admin must approve Atlas."""
    return error == "consent_required" or any(
        code in description for code in ("AADSTS90094", "AADSTS90095", "AADSTS65001")
    )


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
