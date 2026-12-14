"""The models Settings › Language offers for a provider: the ones its own model list serves to the
user's key that are chat models calling tools, newest first, with Atlas's recommended one marked;
Atlas's suggestions (`Provider.models`) when there is no key yet or the list can't be read. How
each provider's list reads is its row's `list_shape` (`model_providers`); the user's own model
server lists what it has (`model_server.listed`). The key is used for this one read and never kept
(docs/adr/2026-12-05-the-model-choice-lists-what-the-users-key-can-run.md)."""

import hashlib
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import cast

import httpx2
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from atlas.harness import model_server, own_model
from atlas.harness.model_server import ServerUnfit, ServerUnreached
from atlas.model_providers import ModelListShape, Provider, ServerAddress
from atlas.store.model_keys import ReasoningEffort

logger = logging.getLogger(__name__)

_ASK_SECONDS = 15.0
_CACHE_SECONDS = 600.0
_cache: dict[tuple[str, str, str, int], tuple[float, list["_Listed"]]] = {}


def clear_cache() -> None:
    _cache.clear()


def map_efforts(levels: object) -> tuple[ReasoningEffort, ...] | None:
    """Map provider/CLI effort level names into Atlas's ordered ReasoningEffort tuple."""
    if not isinstance(levels, list | tuple):
        return None
    mapped: list[ReasoningEffort] = []
    for raw in cast(list[object] | tuple[object, ...], levels):
        if isinstance(raw, dict):
            entry = cast(dict[str, object], raw)
            token = entry.get("reasoningEffort") or entry.get("effort")
        else:
            token = raw
        if not isinstance(token, str):
            continue
        lowered = token.strip().lower()
        effort: ReasoningEffort | None = (
            "low"
            if lowered in ("none", "minimal", "low")
            else "medium"
            if lowered == "medium"
            else "high"
            if lowered == "high"
            else "xhigh"
            if lowered == "xhigh"
            else "max"
            if lowered == "max"
            else "ultra"
            if lowered == "ultra"
            else None
        )
        if effort is not None and effort not in mapped:
            mapped.append(effort)
    return tuple(mapped) if mapped else None


@dataclass(frozen=True)
class ModelChoice:
    """A model the user can choose: its name as the provider takes it, the provider's own name for
    it when it gives one, whether Atlas recommends it, and supported reasoning efforts if known."""

    name: str
    shown: str | None
    recommended: bool
    efforts: tuple[ReasoningEffort, ...] | None = None


@dataclass(frozen=True)
class ModelList:
    """The models offered, and whether they are the provider's own list for the key (`listed`)
    or Atlas's suggestions."""

    models: tuple[ModelChoice, ...]
    listed: bool


@dataclass(frozen=True)
class _Listed:
    """One model as a provider's list names it, kept only if Atlas can run it."""

    name: str
    shown: str | None
    # When the provider says it came out, in seconds; None: its list doesn't say.
    created: float | None
    runs: bool


class _Answer(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _OpenAiModel(_Answer):
    id: str
    # DeepSeek names each model (`DeepSeek-V4.1-Flash`); OpenAI and Kimi don't.
    name: str | None = None
    created: int | None = None


class _OpenAiList(_Answer):
    data: list[_OpenAiModel]


class _AnthropicModel(_Answer):
    id: str
    display_name: str | None = None
    created_at: datetime | None = None
    # "active", "deprecated" or "retired": only an active one is offered.
    lifecycle: str = "active"


class _AnthropicList(_Answer):
    data: list[_AnthropicModel]


class _Architecture(_Answer):
    output_modalities: list[str] = ["text"]


class _OpenRouterModel(_Answer):
    id: str
    name: str | None = None
    created: int | None = None
    supported_parameters: list[str] = []
    architecture: _Architecture = _Architecture()


class _OpenRouterList(_Answer):
    data: list[_OpenRouterModel]


class _GeminiModel(_Answer):
    name: str
    displayName: str | None = None
    supportedGenerationMethods: list[str] = []


class _GeminiList(_Answer):
    models: list[_GeminiModel]


async def offered(
    chosen: Provider,
    key: SecretStr | None,
    address: ServerAddress | None,
    tried: Mapping[str, bool],
    *,
    refresh: bool = False,
) -> ModelList:
    """The models to offer for `chosen` on `key`: its list's tool-calling chat models, newest
    first, or Atlas's suggestions when there is no key (unless `chosen.public_models_path` serves
    a public catalog, or a model server at `address`), the provider can't be asked, or its list has
    none Atlas runs. A model Save has tried (`tried`: whether it ran) is offered by that try,
    before the list's own rule."""
    secret = key.get_secret_value() if key is not None else ""
    cache_key = (
        chosen.name,
        hashlib.sha256(secret.encode()).hexdigest() if secret else "",
        str(address) if address is not None else "",
        id(own_model.http()),
    )
    now = time.monotonic()  # real clock: cache expiry for provider model lists
    cached = None if refresh else _cache.get(cache_key)
    listed: list[_Listed] | None
    if cached is not None and now - cached[0] < _CACHE_SECONDS:
        listed = cached[1]
    elif chosen.base_url is None:
        listed = await _on_server(address, key or SecretStr(""))
    elif secret:
        listed = await _from_provider(chosen, key)
    elif chosen.public_models_path is not None:
        listed = await _from_provider(chosen, None)
    else:
        listed = None
    if listed is not None and (cached is None or refresh or now - cached[0] >= _CACHE_SECONDS):
        _cache[cache_key] = (now, listed)
    runnable = [each for each in listed or () if tried.get(each.name, each.runs)]
    if not runnable:
        return suggested(chosen)
    _newest_first(runnable)
    return ModelList(
        tuple(
            ModelChoice(each.name, each.shown, each.name == chosen.default_model)
            for each in runnable
        ),
        listed=True,
    )


def suggested(chosen: Provider) -> ModelList:
    """Atlas's suggestions for `chosen`, its recommended one first."""
    return ModelList(
        tuple(ModelChoice(name, None, name == chosen.default_model) for name in chosen.models),
        listed=False,
    )


async def _from_provider(chosen: Provider, key: SecretStr | None) -> list[_Listed] | None:
    assert chosen.base_url is not None
    secret = key.get_secret_value() if key is not None else ""
    headers = own_model.key_headers(chosen, secret) if secret else {}
    path = (
        chosen.models_path or chosen.check_path
        if secret
        else chosen.public_models_path or chosen.check_path
    )
    url = chosen.base_url + path
    try:
        async with httpx2.AsyncClient(transport=own_model.http(), timeout=_ASK_SECONDS) as client:
            answer = await client.get(url, headers=headers)
    except httpx2.HTTPError as error:
        logger.info("%s couldn't be asked for its models: %s", chosen.shown, type(error).__name__)
        return None
    if answer.status_code != 200:
        logger.info("%s answered its model list with %s", chosen.shown, answer.status_code)
        return None
    try:
        return _READS[chosen.list_shape](answer.content, chosen.not_chat)
    except ValidationError:
        logger.warning("%s's model list wasn't in the shape Atlas reads", chosen.shown)
        return None


async def _on_server(address: ServerAddress | None, key: SecretStr) -> list[_Listed] | None:
    if address is None:
        return None
    try:
        names = await model_server.listed(address, key)
    except (ServerUnfit, ServerUnreached):
        return None
    return [_Listed(name, None, None, runs=True) for name in names]


def _not_chat(name: str, not_chat: tuple[str, ...]) -> bool:
    lowered = name.lower()
    return any(fragment in lowered for fragment in not_chat)


def _openai(content: bytes, not_chat: tuple[str, ...]) -> list[_Listed]:
    return [
        _Listed(each.id, each.name, each.created, runs=not _not_chat(each.id, not_chat))
        for each in _OpenAiList.model_validate_json(content).data
    ]


def _anthropic(content: bytes, not_chat: tuple[str, ...]) -> list[_Listed]:
    return [
        _Listed(
            each.id,
            each.display_name,
            each.created_at.timestamp() if each.created_at else None,
            runs=each.lifecycle == "active" and not _not_chat(each.id, not_chat),
        )
        for each in _AnthropicList.model_validate_json(content).data
    ]


def _openrouter(content: bytes, not_chat: tuple[str, ...]) -> list[_Listed]:
    # openrouter.ai/docs/api/api-reference/models/get-models: each model names the request
    # parameters it takes in `supported_parameters`, one without "tools" calling none, and what
    # it answers with in `output_modalities`.
    return [
        _Listed(
            each.id,
            each.name,
            each.created,
            runs="tools" in each.supported_parameters
            and "text" in each.architecture.output_modalities
            and "image" not in each.architecture.output_modalities
            and not _not_chat(each.id, not_chat),
        )
        for each in _OpenRouterList.model_validate_json(content).data
    ]


def _gemini(content: bytes, not_chat: tuple[str, ...]) -> list[_Listed]:
    # aistudio.google.com/api-reference/models: a model's `name` is "models/<id>", and the calls
    # it takes are its `supportedGenerationMethods`; Atlas's calls are generateContent's.
    listed: list[_Listed] = []
    for each in _GeminiList.model_validate_json(content).models:
        name = each.name.removeprefix("models/")
        runs = "generateContent" in each.supportedGenerationMethods and not _not_chat(
            name, not_chat
        )
        listed.append(_Listed(name, each.displayName, None, runs=runs))
    return listed


_READS: dict[ModelListShape, Callable[[bytes, tuple[str, ...]], list[_Listed]]] = {
    "openai": _openai,
    "anthropic": _anthropic,
    "openrouter": _openrouter,
    "gemini": _gemini,
}


def _newest_first(listed: list[_Listed]) -> None:
    """Sorts `listed` newest first: by the date the list gives, else by the version in the name,
    so on a list that gives none (Gemini's, DeepSeek's) gemini-4 comes before gemini-3.8."""
    listed.sort(key=lambda each: _versioned(each.name), reverse=True)
    listed.sort(key=lambda each: (each.created is not None, each.created or 0.0), reverse=True)


def _versioned(name: str) -> list[tuple[int, str]]:
    return [(int(part), "") if part.isdigit() else (-1, part) for part in _DIGITS.split(name)]


_DIGITS = re.compile(r"(\d+)")
