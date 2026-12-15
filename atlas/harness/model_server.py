"""The check of the user's own model server before Atlas keeps it, in Settings › Language
(docs/adr/2026-12-03-a-user-can-run-atlas-on-their-own-model-server.md)."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from atlas import config
from atlas.harness import own_model
from atlas.model_providers import ServerAddress, ServerModel, server_address

logger = logging.getLogger(__name__)

INSTRUCTIONS_TOKENS = 58_000
LEAST_WINDOW = 96 * 1024
# Ollama names window sizes in powers of two.
GOOD_WINDOW = 131_072
# Flash attention lets Ollama keep its cache at 8 bits, about half the memory
# (docs.ollama.com/faq).
OLLAMA_LESS_MEMORY = "OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0"
_ASK_SECONDS = 15.0
_CALL_SECONDS = 180.0
_PING = {
    "type": "function",
    "name": "Ping",
    "description": "Answer the check.",
    "parameters": {
        "type": "object",
        "properties": {"word": {"type": "string"}},
        "required": ["word"],
        "additionalProperties": False,
    },
}
_ASKED = "Call the Ping tool with the word ready."
_NEWER = (
    "Your model server doesn't serve the Responses API Atlas talks to. Update it: Ollama 0.13.3"
    " or later, LM Studio 0.3.29 or later, or a recent llama.cpp or vLLM."
)


class ServerUnfit(ValueError):
    """The server answered, and Atlas can't run on the model as it is; the message says why and
    what to change, in the user's words."""


class ServerUnreached(ValueError):
    """Nothing answered, or not in time; the message says what to check, in the user's words."""


class _Answer(BaseModel):
    """What a server answered, read for the fields the check uses; the rest is the server's."""

    model_config = ConfigDict(extra="ignore")


class _Listed(_Answer):
    id: str
    max_model_len: int | None = None


class _Models(_Answer):
    data: list[_Listed]


class _Version(_Answer):
    version: str


class _Shown(_Answer):
    """Ollama's `/api/show`: what the model can do, and the window it was trained for under
    `<architecture>.context_length`."""

    capabilities: list[str] = []
    model_info: dict[str, Any] = {}

    @property
    def trained(self) -> int | None:
        return next(
            (
                value
                for name, value in self.model_info.items()
                if name.endswith(".context_length") and isinstance(value, int)
            ),
            None,
        )


class _Running(_Answer):
    name: str
    context_length: int | None = None


class _Ps(_Answer):
    """Ollama's `/api/ps`: the models loaded, each with the window it was loaded with."""

    models: list[_Running] = []


class _Settings(_Answer):
    n_ctx: int | None = None


class _Props(_Answer):
    """llama.cpp's `/props`."""

    default_generation_settings: _Settings = _Settings()


class _Item(_Answer):
    type: str


class _Reply(_Answer):
    output: list[_Item] = []


async def check(address: ServerAddress, model: str, key: SecretStr) -> ServerModel:
    """What the server at `address` offers of `model`, with `key` when the user gave one. Raises
    ServerUnfit or ServerUnreached, in the user's words."""
    plain = key.get_secret_value()
    headers = {"authorization": f"Bearer {plain}"} if plain else {}
    timeout = httpx2.Timeout(_ASK_SECONDS)
    async with httpx2.AsyncClient(
        transport=own_model.http(), timeout=timeout, headers=headers
    ) as client:
        base, listed = await _models(client, address, headers)
        root = base.removesuffix("/v1")
        ollama = await _read(client, "GET", f"{root}/api/version", _Version) is not None
        _listed_has(model, listed, ollama=ollama)
        shown = (await _read(client, "POST", f"{root}/api/show", _Shown, {"model": model})) or (
            _Shown()
        )
        acts = await _calls_a_tool(client, base, model, headers)
        window = await _window(client, root, model, listed, shown, ollama=ollama)
    if window is not None and window < LEAST_WINDOW:
        raise ServerUnfit(_too_small(model, window, shown.trained, ollama=ollama))
    sees = "vision" in shown.capabilities if ollama else True
    return ServerModel(base, window, acts=acts, sees=sees)


async def listed(address: ServerAddress, key: SecretStr) -> list[str]:
    """The models the server at `address` has that call tools, as it lists them: on Ollama, those
    `/api/show` names the `tools` capability for (docs.ollama.com/api/show), which leaves out an
    embedding model; elsewhere, every one but those named for embeddings. Raises ServerUnfit or
    ServerUnreached, in the user's words, as `check` does."""
    plain = key.get_secret_value()
    headers = {"authorization": f"Bearer {plain}"} if plain else {}
    timeout = httpx2.Timeout(_ASK_SECONDS)
    async with httpx2.AsyncClient(
        transport=own_model.http(), timeout=timeout, headers=headers
    ) as client:
        base, models = await _models(client, address, headers)
        root = base.removesuffix("/v1")
        names = [each.id for each in models]
        if await _read(client, "GET", f"{root}/api/version", _Version) is None:
            return [name for name in names if "embed" not in name.lower()]
        shown = await asyncio.gather(
            *(_read(client, "POST", f"{root}/api/show", _Shown, {"model": name}) for name in names)
        )
    return [
        name
        for name, each in zip(names, shown, strict=True)
        if each and "tools" in each.capabilities
    ]


_LOCAL_PROBES: tuple[tuple[str, str], ...] = (
    ("Ollama", "http://127.0.0.1:11434"),
    ("LM Studio", "http://127.0.0.1:1234"),
)
_DETECT_SECONDS = 2.0


@dataclass(frozen=True)
class DetectedServer:
    """A local OpenAI-compatible model server detected on loopback on self-hosted Atlas."""

    name: str
    address: str
    models: tuple[str, ...]
    needs_key: bool


async def detect_local() -> list[DetectedServer]:
    """Probe the standard loopback ports for Ollama (:11434) and LM Studio (:1234) on self-hosted
    Atlas. Always returns empty on hosted Atlas, and never probes user-supplied addresses."""
    if not config.capabilities().local_model_servers:
        return []
    timeout = httpx2.Timeout(_DETECT_SECONDS)
    async with httpx2.AsyncClient(transport=own_model.http(), timeout=timeout) as client:
        found = await asyncio.gather(
            *(_probe_local(client, label, root) for label, root in _LOCAL_PROBES)
        )
    return [server for server in found if server is not None]


async def _probe_local(client: httpx2.AsyncClient, label: str, root: str) -> DetectedServer | None:
    try:
        answer = await client.get(f"{root}/v1/models")
    except httpx2.HTTPError:
        return None
    if answer.status_code in (401, 403):
        return DetectedServer(label, root, (), needs_key=True)
    listed_models = _parsed(answer, _Models) if answer.status_code == 200 else None
    if listed_models is None:
        return None
    names = [each.id for each in listed_models.data]
    if await _read(client, "GET", f"{root}/api/version", _Version) is not None:
        shown = await asyncio.gather(
            *(_read(client, "POST", f"{root}/api/show", _Shown, {"model": name}) for name in names)
        )
        tool_models = [
            name
            for name, each in zip(names, shown, strict=True)
            if each and "tools" in each.capabilities
        ]
        chosen = tool_models if any(shown) else [n for n in names if "embed" not in n.lower()]
        return DetectedServer("Ollama", root, tuple(chosen), needs_key=False)
    return DetectedServer(
        label,
        root,
        tuple(name for name in names if "embed" not in name.lower()),
        needs_key=False,
    )


def notes(model: str, server: ServerModel) -> list[str]:
    """What the user reads beside their saved model server: what Atlas can't do on the model,
    and a warning when what goes to it crosses the network unencrypted."""
    said: list[str] = []
    if not server.acts:
        said.append(
            f"{model} can't call tools, so Atlas can chat with it but not act: it can't search,"
            " read your email or browse. Choose a model that calls tools to let Atlas work."
        )
    if not server.sees:
        said.append(
            f"{model} can't take pictures, so Atlas can't look at web pages or pictures you send"
            " it."
        )
    if server_address(server.address).exposed:
        said.append(
            "What Atlas and your model say to each other crosses your network unencrypted, over"
            " plain http. Use this only on a network you trust."
        )
    return said


async def _models(
    client: httpx2.AsyncClient, address: ServerAddress, headers: dict[str, str]
) -> tuple[str, list[_Listed]]:
    root = address.url.removesuffix("/v1")
    answered = False
    for base in (f"{root}/v1", root):
        try:
            answer = await client.get(f"{base}/models", headers=headers)
        except httpx2.HTTPError as error:
            logger.info("model server at %s didn't answer: %s", base, type(error).__name__)
            continue
        answered = True
        if answer.status_code in (401, 403):
            raise ServerUnfit(
                "Your model server asks for a key, and refused the one given. Put the key it"
                " takes in the key box."
                if headers
                else "Your model server asks for a key. Put it in the key box."
            )
        listed = _parsed(answer, _Models)
        if listed is not None:
            return base, listed.data
    if answered:
        raise ServerUnfit(
            f"Something answers at {address.url}, but it doesn't list models as a model server"
            " does. Check the address and port."
        )
    said = (
        f"Atlas couldn't reach a model server at {address.url}. Check it's running, and that the"
        " address and port are the ones it prints."
    )
    if not address.on_this_computer:
        said += (
            " On another computer, Ollama answers only that computer until it is started with"
            " OLLAMA_HOST=0.0.0.0."
        )
    raise ServerUnreached(said)


def _listed_has(model: str, listed: list[_Listed], *, ollama: bool) -> None:
    ids = [each.id for each in listed]
    # Ollama lists a model pulled without a tag under its `latest`, and takes it by either name.
    if model in ids or (":" not in model and f"{model}:latest" in ids):
        return
    has = f"It has {_and(ids[:8])}." if ids else "It has none yet."
    pull = f" Download it with `ollama pull {model}`." if ollama else ""
    raise ServerUnfit(f"Your model server has no model named {model}. {has}{pull}")


async def _calls_a_tool(
    client: httpx2.AsyncClient, base: str, model: str, headers: dict[str, str]
) -> bool:
    body: dict[str, Any] = {
        "model": model,
        "store": False,
        "input": [{"role": "user", "content": _ASKED}],
        "tools": [_PING],
        "max_output_tokens": 4096,
    }
    answer = await _call(client, base, body, headers)
    if answer.status_code == 400 and "tool" in answer.text.lower():
        del body["tools"]
        answer = await _call(client, base, body, headers)
        if answer.status_code == 200:
            return False
    if answer.status_code == 404:
        raise ServerUnfit(_NEWER)
    reply = _parsed(answer, _Reply) if answer.status_code == 200 else None
    if reply is None:
        logger.warning(
            "model server refused the check's call: %s %s", answer.status_code, answer.text[:300]
        )
        raise ServerUnreached(
            "Your model server couldn't answer a short test. Check its own window or log for why,"
            " then try again."
        )
    return any(each.type == "function_call" for each in reply.output)


async def _call(
    client: httpx2.AsyncClient, base: str, body: dict[str, Any], headers: dict[str, str]
) -> httpx2.Response:
    try:
        return await client.post(
            f"{base}/responses", json=body, headers=headers, timeout=_CALL_SECONDS
        )
    except httpx2.TimeoutException:
        raise ServerUnreached(
            f"Your model server didn't answer a short test within {_CALL_SECONDS / 60:g} minutes."
            " A model this slow would keep you waiting on every answer; try a smaller one, or a"
            " computer with a graphics card."
        ) from None
    except httpx2.HTTPError as error:
        logger.info("model server dropped the check's call: %s", type(error).__name__)
        raise ServerUnreached(
            "Your model server stopped answering during a short test. Check it's still running,"
            " then try again."
        ) from None


async def _window(
    client: httpx2.AsyncClient,
    root: str,
    model: str,
    listed: list[_Listed],
    shown: _Shown,
    *,
    ollama: bool,
) -> int | None:
    if ollama:
        running = await _read(client, "GET", f"{root}/api/ps", _Ps)
        loaded = next(
            (
                each.context_length
                for each in (running.models if running else ())
                if each.name in (model, f"{model}:latest")
            ),
            None,
        )
        trained = shown.trained
        if loaded is not None and trained is not None:
            return min(loaded, trained)
        return loaded or trained
    for each in listed:
        if each.id == model and each.max_model_len is not None:
            return each.max_model_len
    props = await _read(client, "GET", f"{root}/props", _Props)
    return props.default_generation_settings.n_ctx if props else None


def _too_small(model: str, window: int, trained: int | None, *, ollama: bool) -> str:
    needs = (
        f"Atlas's instructions and tools alone take about {INSTRUCTIONS_TOKENS:,} tokens, so it"
        f" needs a window of at least {LEAST_WINDOW:,}"
    )
    if trained is not None and trained < LEAST_WINDOW:
        return (
            f"{model} holds at most {trained:,} tokens. {needs}. Choose a model with a larger"
            " window."
        )
    if ollama:
        return (
            f"Ollama runs {model} with room for {window:,} tokens. {needs}. In Ollama's settings"
            " set the context length to 128k, or start Ollama with"
            f" OLLAMA_CONTEXT_LENGTH={GOOD_WINDOW}, then save again. To use about half the memory"
            f" for that window, also start Ollama with {OLLAMA_LESS_MEMORY}."
        )
    return (
        f"Your model server runs {model} with room for {window:,} tokens. {needs}. Start it with"
        f" a larger one (llama-server's --ctx-size {GOOD_WINDOW}, vLLM's --max-model-len"
        f" {GOOD_WINDOW}, or LM Studio's context length), then save again."
    )


async def _read[Read: _Answer](
    client: httpx2.AsyncClient,
    method: str,
    url: str,
    shape: type[Read],
    body: dict[str, Any] | None = None,
) -> Read | None:
    try:
        answer = await client.request(method, url, json=body)
    except httpx2.HTTPError:
        return None
    return _parsed(answer, shape) if answer.status_code == 200 else None


def _parsed[Read: _Answer](answer: httpx2.Response, shape: type[Read]) -> Read | None:
    try:
        return shape.model_validate_json(answer.content)
    except ValidationError:
        return None


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
