"""An app of the apps table the rep connects with a key they paste, which every call carries
(`apps.connects_with_key`): to its API (Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal,
Smartlead), or as the bearer on its MCP server (SignalHire). It has no code of the app's own: its
app as the providers list holds it, which only names it, and testing a key before Atlas keeps it,
by the free read its entry names (`KeyCheck`), sent as the rep with the key and the settings given
beside it (Nutshell's login email), as any call is (`api_apps.send`, `mcp_apps.run`). A key the
app refuses is refused in the app's own words, as is one it answers as though it took it but with
a negative number where its entry says so (ZeroBounce's -1 credits). Whose account the key is
comes from that read's answer and the rep's login there; the key itself is never logged, and is
kept as the connection's secret by the caller (`tokens.save_key`)."""

from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.apps import ApiRoute, App, KeyCheck
from atlas.integrations import api_accounts, api_apps, mcp_apps
from atlas.integrations.app_actions import field_at
from atlas.integrations.errors import ProviderError, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp


def key_app(app: App) -> OAuthApp:
    """The app as the providers list holds it. It takes a key, not a sign-in, so the app only
    names it."""
    return OAuthApp(
        provider=app.id,
        name=app.name,
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


async def check_key(
    app: App, http: httpx.AsyncClient, key: str, settings: Mapping[str, str]
) -> KeyAccount:
    """Whose account `key` is in `app`, once the free read its entry names works with it and the
    `settings` given beside it: the read's account fields and the rep's login there (lowercased),
    together its account key, the login its address. Raises KeyRefused in the rep's words: the
    app refusing the key (in its own words where it gave some, or answering it with a negative
    number where its entry says that means a refusal), busy, not answering, or not saying whose
    account the key is."""
    if custom := api_accounts.CUSTOM_CHECKS.get(app.id):
        return await custom(app, http, key, settings)
    check = cast(KeyCheck, app.key_check)
    route, login = app.route, ""
    if isinstance(route, ApiRoute) and route.login:
        login = settings.get(route.login, "").strip()
    try:
        if isinstance(route, ApiRoute):
            answer = await _read_on_api(app, http, key, check, settings, login)
        else:
            answer = await mcp_apps.run(app, http, key, check.action, dict(check.arguments))
    except ProviderError as error:
        if error.status is None:
            raise KeyRefused(f"Atlas couldn't test that key: {error}") from error
        raise _refused(app.name, error.status, error.said, login) from error
    except httpx.HTTPError as error:
        raise KeyRefused(f"{app.name} didn't answer. Nothing was stored; try again.") from error
    negative = check.refused_when_negative
    if negative and _negative(answer, negative):
        said = f"it answered {negative} {field_at(answer, negative)}, as it does for a key it"
        raise _refused(app.name, 401, f"{said} doesn't know", login)
    parts = [field_at(answer, path) for path in check.account]
    for path, setting in check.matches_settings.items():
        if field_at(answer, path).casefold() != settings.get(setting, "").casefold():
            raise KeyRefused(
                f"{app.name} did not verify the selected {setting}. Nothing was stored."
            )
    if not all(parts):
        raise KeyRefused(f"{app.name} didn't say whose account that key is for. Try again.")
    address = login.lower()
    identity = [settings[s.id] for s in app.settings if s.identity and s.id in settings]
    return KeyAccount(
        key=":".join([*identity, *parts, *([address] if address else [])]),
        name=" · ".join(parts) if identity else "",
        address=address,
    )


async def _read_on_api(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    check: KeyCheck,
    settings: Mapping[str, str],
    login: str,
) -> dict[str, Any]:
    """The answer to the key's test read on the app's API. Raises KeyRefused for a refusal,
    ProviderError with nothing sent, httpx errors when the app doesn't answer."""
    response = await api_apps.send(app, http, key, check.action, dict(check.arguments), settings)
    if response.is_error:
        raise _refused(app.name, response.status_code, said_in(response), login)
    return api_apps.answered(app, response)


def _negative(answer: dict[str, Any], path: str) -> bool:
    """Whether the answer holds a negative number at `path`, written as words too."""
    try:
        return float(field_at(answer, path)) < 0
    except ValueError:
        return False


def _refused(name: str, status: int, said: str, login: str) -> KeyRefused:
    because = f" ({said.rstrip('.')})" if said.rstrip(".") else ""
    if status in (401, 403):
        with_login = f" with {login}" if login else ""
        fix = "Check both" if login else "Check you copied all of it"
        return KeyRefused(
            f"{name} didn't accept that key{with_login}{because}. {fix}, then try again."
        )
    if status in (429, 503):
        return KeyRefused(f"{name} is busy just now. Nothing was stored; try again in a minute.")
    return KeyRefused(
        f"{name} answered with an error ({status}){because}. Nothing was stored; try again."
    )
