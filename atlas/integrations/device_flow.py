"""A sign-in by code, the device flow (RFC 8628), as GitHub's OAuth apps take it: the vendor gives a
code for the user to type on its page, and the engine asks it, no more often than it says, whether
they have. A public client sends its ID alone, never a secret. The tokens it gives here never
expire and have no refresh token (GitHub's OAuth app with expiring tokens off)."""

from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.integrations.oauth import OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

GRANT = "urn:ietf:params:oauth:grant-type:device_code"
# How long to wait between asks when the vendor doesn't say, and how much longer after it asks
# Atlas to slow down (RFC 8628, 3.5).
_INTERVAL = 5.0
_SLOWER = 5.0


@dataclass(frozen=True)
class DeviceCode:
    """What the vendor gave for one sign-in: the code it is asked about, the one the user types
    at `verification_uri`, how many seconds apart to ask, and when it runs out (Unix seconds)."""

    device_code: str
    user_code: str
    verification_uri: str
    interval: float
    expires_at: float


@dataclass(frozen=True)
class Pending:
    """The user hasn't entered the code yet: ask again in `interval` seconds."""

    interval: float


@dataclass(frozen=True)
class Ended:
    """The sign-in is over unconnected: the code ran out, or the user (or the vendor) said no,
    with the vendor's error."""

    why: Literal["expired", "refused"]
    error: str


async def start(
    app: OAuthApp, http: httpx.AsyncClient, *, code_url: str, scopes: tuple[str, ...], now: float
) -> DeviceCode:
    """A new code for the user to enter, `now` being Unix seconds. Raises OAuthError when the
    vendor refuses (the app's device flow off), httpx errors when it doesn't answer."""
    answer = await _post(http, code_url, {"client_id": app.client_id, "scope": " ".join(scopes)})
    error = answer.get("error")
    if error:
        raise OAuthError(str(error), str(answer.get("error_description") or ""))
    try:
        return DeviceCode(
            device_code=str(answer["device_code"]),
            user_code=str(answer["user_code"]),
            verification_uri=str(answer["verification_uri"]),
            interval=float(answer.get("interval") or _INTERVAL),
            expires_at=now + float(answer["expires_in"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise OAuthError("no_device_code", "The vendor sent no usable code.") from error


async def ask(
    app: OAuthApp, http: httpx.AsyncClient, code: DeviceCode, *, interval: float
) -> Tokens | Pending | Ended:
    """Whether the user has entered `code`: their tokens, the wait before asking again (`interval`
    unless the vendor asks for longer), or why it ended. Raises httpx errors when the vendor
    doesn't answer, OAuthError when it sends no token it should have."""
    form = {"client_id": app.client_id, "device_code": code.device_code, "grant_type": GRANT}
    answer = await _post(http, app.token_url, form)
    match answer.get("error"):
        case None | "":
            pass
        case "authorization_pending":
            return Pending(interval)
        case "slow_down":
            said = answer.get("interval")
            return Pending(float(said) if isinstance(said, int | float) else interval + _SLOWER)
        case "expired_token":
            return Ended("expired", "expired_token")
        case error:
            return Ended("refused", str(error))
    access = answer.get("access_token")
    if not isinstance(access, str) or not access:
        raise OAuthError("no_token", "The vendor sent no token.")
    scope = str(answer.get("scope") or "")
    return Tokens(access, "", None, tuple(scope.replace(",", " ").split()))


async def _post(http: httpx.AsyncClient, url: str, form: dict[str, str]) -> dict[str, Any]:
    response = await http.post(url, data=form, headers={"Accept": "application/json"})
    try:
        body: object = response.json()
    except ValueError:
        body = {}
    answer = cast(dict[str, Any], body) if isinstance(body, dict) else {}
    if response.is_error and not answer.get("error"):
        raise OAuthError(str(response.status_code))
    return answer
