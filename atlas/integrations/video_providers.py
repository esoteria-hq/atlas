"""Provider key checks and local server checks for Settings › Models › Video."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import httpx2

from atlas.model_providers import AddressRefused, server_address
from atlas.video_models import CloudVideoProviderId, VideoProvider

_CHECK_SECONDS = 20.0
_GEMINI = "https://generativelanguage.googleapis.com/v1beta"
_ANTHROPIC_VERSION = "2023-06-01"


@dataclass(frozen=True)
class KeyCheck:
    """Whether a key or local server worked, in a sentence for Settings."""

    works: bool
    said: str


def http_client(timeout: float = _CHECK_SECONDS) -> httpx2.AsyncClient:
    """The HTTP client key and server checks go through; tests replace it with fakes."""
    return httpx2.AsyncClient(timeout=timeout)


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _refuses_401_403(response: httpx2.Response) -> bool:
    return response.status_code in (401, 403)


def _gemini_refuses(response: httpx2.Response) -> bool:
    if response.status_code in (401, 403):
        return True
    if response.status_code != 400:
        return False
    said = _json(response)
    if not isinstance(said, dict):
        return False
    err = cast(dict[str, Any], said).get("error")
    details = cast(dict[str, Any], err).get("details") if isinstance(err, dict) else None
    if not isinstance(details, list):
        return False
    return any(
        isinstance(item, dict) and cast(dict[str, Any], item).get("reason") == "API_KEY_INVALID"
        for item in cast(list[Any], details)
    )


@dataclass(frozen=True)
class _CheckSpec:
    request: Callable[[str], httpx2.Request]
    refuses: Callable[[httpx2.Response], bool] = _refuses_401_403


_SPECS: dict[CloudVideoProviderId, _CheckSpec] = {
    "gemini": _CheckSpec(
        lambda key: httpx2.Request("GET", f"{_GEMINI}/models", headers={"x-goog-api-key": key}),
        refuses=_gemini_refuses,
    ),
    "openai": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}
        )
    ),
    "anthropic": _CheckSpec(
        lambda key: httpx2.Request(
            "GET",
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": _ANTHROPIC_VERSION},
        )
    ),
    "openrouter": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
        )
    ),
    "deepseek": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://api.deepseek.com/models", headers={"Authorization": f"Bearer {key}"}
        )
    ),
    "kimi": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://api.moonshot.ai/v1/models", headers={"Authorization": f"Bearer {key}"}
        )
    ),
}


async def check_key(provider: VideoProvider, key: str) -> KeyCheck:
    """Check whether cloud `provider` accepts `key` using its cheapest read endpoint."""
    if provider.id == "model-server":
        return KeyCheck(
            works=False, said="Configure the local server address instead of a cloud key."
        )
    spec = _SPECS[provider.id]
    try:
        async with http_client() as client:
            response = await client.send(spec.request(key))
    except httpx2.HTTPError:
        return KeyCheck(works=False, said=f"Atlas couldn't reach {provider.name}. Try again.")
    if spec.refuses(response):
        return KeyCheck(
            works=False, said=f"{provider.name} refused this key. Check you copied all of it."
        )
    if response.is_error:
        return KeyCheck(
            works=False,
            said=(
                f"Atlas couldn't check the key ({provider.name} answered HTTP"
                f" {response.status_code})."
            ),
        )
    return KeyCheck(works=True, said=f"Your {provider.name} key works.")


def _server_models_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    return f"{clean}/models" if clean.endswith("/v1") else f"{clean}/v1/models"


async def check_server(address: str, model: str, key: str | None = None) -> tuple[KeyCheck, str]:
    """Validate and probe a local OpenAI-compatible model server for video understanding.

    Returns `(KeyCheck, normalized_base_url)` where `normalized_base_url` ends with `/v1` when
    the server answers there.
    """
    try:
        parsed = server_address(address)
    except AddressRefused as refused:
        return KeyCheck(works=False, said=str(refused)), ""
    clean_model = model.strip()
    if not clean_model:
        return (
            KeyCheck(works=False, said="Enter a vision model ID installed on your server."),
            parsed.url,
        )
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    target = _server_models_url(parsed.url)
    base_v1 = target.removesuffix("/models")
    try:
        async with http_client() as client:
            response = await client.get(target, headers=headers)
    except httpx2.HTTPError:
        return (
            KeyCheck(works=False, said=f"Atlas couldn't reach your model server at {parsed.url}."),
            base_v1,
        )
    if response.status_code in (401, 403):
        return KeyCheck(works=False, said="Your model server refused the key."), base_v1
    if response.is_error:
        return (
            KeyCheck(works=False, said=f"Your model server answered HTTP {response.status_code}."),
            base_v1,
        )
    return KeyCheck(works=True, said=f"Connected to {clean_model} at {base_v1}."), base_v1
