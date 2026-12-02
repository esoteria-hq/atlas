"""Every provider the user connects with a key they paste, one definition each: testing the key
with one cheap read and saying whose account it is. A native connector's is here, checked against
its entry by `integrations.providers.check_against`; an app of the apps table connected with a key
has one made from its entry (`key_definition`)."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

import httpx

from atlas.apps import app_named, connects_with_key
from atlas.integrations import (
    api_keys,
    clay,
    instantly,
    public_x,
    scrapecreators,
    stripe,
    xquik,
    youtube,
)
from atlas.integrations.clay import clay_app
from atlas.integrations.instantly import instantly_app
from atlas.integrations.keys import KeyAccount
from atlas.integrations.oauth import OAuthApp


@dataclass(frozen=True)
class KeyDefinition:
    """A provider the user connects with a key they paste: nothing to sign in to or refresh."""

    app: Callable[[], OAuthApp]
    # Tests the key with one cheap read and says whose account it is, given the settings asked
    # beside the key (Clay's research function, checked too). Raises KeyRefused.
    check: Callable[[httpx.AsyncClient, str, Mapping[str, str]], Awaitable[KeyAccount]]


# Every native connector the user connects with a key, in the order the Connectors page lists
# them (`check_against`); each app of the apps table connected with a key is one too
# (`key_definition`).
KEY_DEFINITIONS: dict[str, KeyDefinition] = {
    "xquik": KeyDefinition(app=lambda: public_x.x_app("xquik"), check=xquik.check_key),
    "x_official": KeyDefinition(
        app=lambda: public_x.x_app("x_official"), check=public_x.check_official
    ),
    "youtube": KeyDefinition(app=youtube.youtube_app, check=youtube.check_key),
    "scrapecreators": KeyDefinition(
        app=scrapecreators.scrapecreators_app, check=scrapecreators.check_key
    ),
    "clay": KeyDefinition(app=clay_app, check=clay.check_key),
    "instantly": KeyDefinition(
        app=instantly_app, check=lambda http, key, _settings: instantly.check_key(http, key)
    ),
    "stripe": KeyDefinition(
        app=lambda: stripe.stripe_app("", ""),
        check=lambda http, key, _settings: stripe.check_key(http, key),
    ),
}


def key_definition(provider: str) -> KeyDefinition | None:
    """What Atlas does with a provider the user connects with a key: its own entry, or one made
    from its app's entry in the apps table as it is now; None for any other provider."""
    if provider in KEY_DEFINITIONS:
        return KEY_DEFINITIONS[provider]
    app = app_named(provider)
    if app is None or not connects_with_key(app):
        return None
    return KeyDefinition(
        app=lambda: api_keys.key_app(app),
        check=lambda http, key, settings: api_keys.check_key(app, http, key, settings),
    )
