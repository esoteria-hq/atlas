"""An app of the apps table the user connects with a key they paste, which every call carries
(`apps.connects_with_key`): testing a key before Atlas keeps it, by the free read its entry names
(`KeyCheck`). The key itself is never logged, and is kept as the connection's secret by the caller
(`tokens.save_key`)."""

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
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Whose account `key` is in `app`, once the free read its entry names works with it and the
    `settings` given beside it. Raises KeyRefused in the user's words: the app refusing the key,
    busy, not answering, or not saying whose account the key is."""
    if secret_custom := api_accounts.CUSTOM_SECRET_CHECKS.get(app.id):
        return await secret_custom(app, http, key, settings, secrets or {})
    if custom := api_accounts.CUSTOM_CHECKS.get(app.id):
        return await custom(app, http, key, settings)
    check = cast(KeyCheck, app.key_check)
    route, login = app.route, ""
    if isinstance(route, ApiRoute) and route.login:
        login = settings.get(route.login, "").strip()
    try:
        if isinstance(route, ApiRoute):
            answer = await _read_on_api(app, http, key, check, settings, login, secrets)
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
    secrets: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    response = await api_apps.send(
        app, http, key, check.action, dict(check.arguments), settings, secrets
    )
    if response.is_error:
        raise _refused(app.name, response.status_code, said_in(response), login)
    return api_apps.answered(app, response)


def _negative(answer: dict[str, Any], path: str) -> bool:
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
