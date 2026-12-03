"""The model relay's public paths, shared by the gateway and the profile: `POST
/model-relay/<profile>/v1/responses`, and `/v1/messages` for a job on the user's own Anthropic or
OpenRouter key, which name the profile whose coding job's token the request carries. The gateway
sends it on to that profile untouched; the profile checks the token (`atlas.api.model_relay`,
docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md)."""

import re

from starlette.types import Scope

PREFIX = "/model-relay/"
SUFFIX = "/v1/responses"
MESSAGES_SUFFIX = "/v1/messages"
# A profile's name: a user name's characters (profilectl's, or a developer's own off the server).
_PROFILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
# A relay's base address: a public address, then this door for one profile.
_ADDRESS = re.compile(
    rf"(https?://[^\s/]+(?:/[^\s]*)?){re.escape(PREFIX)[:-1]}/{_PROFILE.pattern}/v1"
)


def profile_of(scope: Scope) -> str | None:
    """The profile a model relay request names; None for any other request."""
    path = scope.get("path", "")
    if scope["type"] != "http" or scope.get("method") != "POST":
        return None
    suffix = next((each for each in (SUFFIX, MESSAGES_SUFFIX) if path.endswith(each)), None)
    if not path.startswith(PREFIX) or suffix is None:
        return None
    profile = path[len(PREFIX) : -len(suffix)]
    return profile if _PROFILE.fullmatch(profile) else None


def public_url_of(address: str) -> str | None:
    """The server's public address a relay `address` was built on (`address`'s `public_url`),
    which reaches the profile's other public paths too; None for any other address."""
    found = _ADDRESS.fullmatch(address.rstrip("/"))
    return found[1] if found else None


def address(public_url: str, profile: str) -> str:
    """The base address an OpenAI-compatible client is given for `profile`'s relay, on the server
    at `public_url` (`https://<domain>`): it adds `/responses` itself."""
    return public_url + path(profile)


def path(profile: str) -> str:
    """`profile`'s relay base as a path alone, for the desktop app where the engine has no public
    address (a Self-hosted Atlas): the app reads it against the address it reaches the engine at."""
    return f"{PREFIX}{profile}/v1"
