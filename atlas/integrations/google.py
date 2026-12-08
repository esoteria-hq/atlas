"""Google: Atlas's OAuth client, the scopes it asks for, and the account a sign-in belongs to.

One sign-in asks for every Workspace product Atlas uses at once, so the user never signs in
again when Atlas starts using another
(docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md). Contacts, Tasks, Meet and
Forms wait until Google verifies the sign-in (`HELD_BACK`). Each
scope is the narrowest that still gives full use of its product. Drive is the files Atlas makes
or is given, and Docs, Sheets and Slides are read and edited through their own scopes, so Atlas
asks for no restricted scope but Gmail's
(docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md).
"""

from typing import Any

import httpx

from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

_SCOPE = "https://www.googleapis.com/auth/"

# Each product the user sees, and the scope that gives Atlas full use of it.
PRODUCTS: tuple[tuple[str, str], ...] = (
    ("Gmail", f"{_SCOPE}gmail.modify"),
    ("Calendar", f"{_SCOPE}calendar"),
    ("Drive", f"{_SCOPE}drive.file"),
    ("Contacts", f"{_SCOPE}contacts"),
    ("Tasks", f"{_SCOPE}tasks"),
    ("Meet", f"{_SCOPE}meetings.space.readonly"),
    ("Forms", f"{_SCOPE}forms.body"),
)

# Scopes Connect Google leaves out until Google verifies the sign-in; an account that granted them
# earlier keeps their products
# (docs/adr/2026-12-08-connect-google-asks-for-gmail-calendar-and-drive-alone.md).
HELD_BACK: frozenset[str] = frozenset(
    {
        f"{_SCOPE}contacts",
        f"{_SCOPE}contacts.other.readonly",
        f"{_SCOPE}directory.readonly",
        f"{_SCOPE}tasks",
        f"{_SCOPE}meetings.space.readonly",
        f"{_SCOPE}forms.body",
        f"{_SCOPE}forms.responses.readonly",
    }
)

GOOGLE_SCOPES: tuple[str, ...] = tuple(
    scope
    for scope in (
        "openid",
        f"{_SCOPE}userinfo.email",
        f"{_SCOPE}userinfo.profile",
        *(scope for _, scope in PRODUCTS),
        f"{_SCOPE}documents",
        f"{_SCOPE}spreadsheets",
        f"{_SCOPE}presentations",
        f"{_SCOPE}contacts.other.readonly",
        f"{_SCOPE}directory.readonly",
        f"{_SCOPE}forms.responses.readonly",
    )
    if scope not in HELD_BACK
)

# Scopes an account connected earlier may hold instead, which cover the product's: all of Drive
# read, or all of it read and changed.
_BROADER: dict[str, tuple[str, ...]] = {
    f"{_SCOPE}drive.file": (f"{_SCOPE}drive.readonly", f"{_SCOPE}drive"),
}

_HELD_BACK_PRODUCTS = frozenset(product for product, scope in PRODUCTS if scope in HELD_BACK)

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
        product
        for product, scope in PRODUCTS
        if any(held in scopes for held in (scope, *_BROADER.get(scope, ())))
    ]


def held_back(product: str, scopes: tuple[str, ...]) -> bool:
    """Whether Atlas leaves `product` out for an account that granted `scopes`: Connect Google no
    longer asks for it and the account didn't grant it earlier."""
    return product in _HELD_BACK_PRODUCTS and product not in products(scopes)


def all_of_drive(scopes: tuple[str, ...]) -> bool:
    """Whether the account granted all of Drive, as accounts connected before Drive became only
    the files Atlas makes did, so Drive shows Atlas every file in it."""
    return any(scope in scopes for scope in _BROADER[f"{_SCOPE}drive.file"])
