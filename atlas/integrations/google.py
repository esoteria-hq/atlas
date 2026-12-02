"""Google: Atlas's OAuth client, the scopes it asks for, and the account a sign-in belongs to.

One sign-in asks for every Workspace product at once, so a rep never signs in again when Atlas
starts using another (docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md). Each
scope is the narrowest that still gives full use of its product. Drive is read-only plus the
files Atlas makes, as Grok Bot asks, and Docs, Sheets and Slides are edited through their own
scopes (docs/adr/2026-11-05-google-drive-is-read-only-plus-atlas-files.md).
"""

from typing import Any

import httpx

from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

_SCOPE = "https://www.googleapis.com/auth/"

# Each product the rep sees, and the scope that gives Atlas full use of it.
PRODUCTS: tuple[tuple[str, str], ...] = (
    ("Gmail", f"{_SCOPE}gmail.modify"),
    ("Calendar", f"{_SCOPE}calendar"),
    ("Drive", f"{_SCOPE}drive.readonly"),
    ("Contacts", f"{_SCOPE}contacts"),
    ("Tasks", f"{_SCOPE}tasks"),
    ("Meet", f"{_SCOPE}meetings.space.readonly"),
    ("Chat", f"{_SCOPE}chat.messages"),
    ("Forms", f"{_SCOPE}forms.body"),
)

GOOGLE_SCOPES: tuple[str, ...] = (
    "openid",
    f"{_SCOPE}userinfo.email",
    f"{_SCOPE}userinfo.profile",
    *(scope for _, scope in PRODUCTS),
    f"{_SCOPE}drive.file",
    f"{_SCOPE}documents",
    f"{_SCOPE}spreadsheets",
    f"{_SCOPE}presentations",
    f"{_SCOPE}contacts.other.readonly",
    f"{_SCOPE}directory.readonly",
    f"{_SCOPE}chat.spaces.readonly",
    f"{_SCOPE}forms.responses.readonly",
)

# Accounts connected before Drive went read-only hold the full Drive scope, which covers it.
_BROADER = {f"{_SCOPE}drive.readonly": f"{_SCOPE}drive"}

REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def google_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="google",
        name="Google",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=GOOGLE_SCOPES,
        # A refresh token comes back only when consent is asked for again.
        consent_params={"access_type": "offline", "prompt": "consent"},
    )


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    bearer = {"Authorization": f"Bearer {tokens.access_token}"}
    response = await http.get(_USERINFO_URL, headers=bearer)
    if response.is_error:
        raise OAuthError("userinfo_failed", f"Google answered {response.status_code}.")
    info: dict[str, Any] = response.json()
    return Account(str(info["email"]).lower(), str(info.get("name", "")))


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the account at Google, by its refresh token. Raises httpx errors when
    Google can't be reached or refuses."""
    response = await http.post(REVOKE_URL, data={"token": tokens.refresh_token})
    response.raise_for_status()


def products(scopes: tuple[str, ...]) -> list[str]:
    """The products the granted `scopes` let Atlas use, in Atlas's order."""
    return [
        product for product, scope in PRODUCTS if scope in scopes or _BROADER.get(scope) in scopes
    ]
