"""The user's own model key on the way out
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md)."""

import logging
import sqlite3
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

import httpx2
import openai
from pydantic import SecretStr

from atlas import config
from atlas.harness import subscription_choice
from atlas.harness.compressed_http import llm_http_client
from atlas.harness.fast_side_calls import is_fast_side_call
from atlas.harness.model_apis import OWN_KEY_APIS, ModelApi
from atlas.harness.model_call_limits import Heard
from atlas.harness.model_errors import ModelError, ModelNotSetUp, ModelTooSlow, YourKeyNeeded
from atlas.harness.pricing import Price
from atlas.harness.wall_clock import utc_now
from atlas.model_providers import Provider, ProviderName, ServerModel, provider
from atlas.store import model_keys
from atlas.store.model_keys import OpenedKey

if TYPE_CHECKING:
    from atlas.harness.generate_content_transport import GenerateContentTransport
    from atlas.harness.messages_transport import MessagesTransport
    from atlas.harness.openai_transport import ModelRequest, OpenAITransport, StreamPart

    type OwnTransport = OpenAITransport | MessagesTransport | GenerateContentTransport

logger = logging.getLogger(__name__)

NOTHING = Price(
    input=Decimal(0),
    cached=Decimal(0),
    cache_write=Decimal(0),
    output=Decimal(0),
    long_context_above=10**9,
    long_context_input=Decimal(1),
    long_context_output=Decimal(1),
)
SETTINGS = "Settings › Language"
LOCAL_MODEL_COMPACTION_CAP = 100_000
_ANTHROPIC_VERSION = "2023-06-01"
_http: list[httpx2.AsyncBaseTransport | None] = [None]


def use_http(transport: httpx2.AsyncBaseTransport | None) -> None:
    """Send every call on the user's own key, and every key check, through `transport`."""
    _http[0] = transport


def http() -> httpx2.AsyncBaseTransport | None:
    """The HTTP `use_http` set; None: the network."""
    return _http[0]


# The OpenAI client always sends a key; a server that asks for none ignores it.
NO_KEY = "no-key"
CANT_SEE = (
    "The active local model is text-only and can't take pictures, so Atlas can't see this."
    " To unlock vision, enable a vision model in Settings › Models › Language or"
    " Settings › Models › Video."
)


class CantSee(ModelError):
    """The call would show a picture to a model on the user's own server that takes none."""

    def __init__(self) -> None:
        super().__init__(CANT_SEE, retryable=False)


@dataclass(frozen=True)
class OwnKeyRoute:
    """What a Responses API transport of the user's own model takes in place of models.yaml's;
    on the user's own model server, what its check found (`server`)."""

    api: ModelApi
    price: Price
    budget: int
    server: ServerModel | None = None

    def local_compaction_cap(self) -> int | None:
        """Cap compaction at `LOCAL_MODEL_COMPACTION_CAP` on a local model server; None on cloud."""
        return LOCAL_MODEL_COMPACTION_CAP if self.server is not None else None


type Checked = Literal["works", "refused", "unreached"]
type _Slot = Literal["primary", "background", "subagent", "side"]


async def check_key(chosen: Provider, key: SecretStr) -> Checked:
    """One free read with `key` (the provider's `check_path`): it works, the provider refused it
    (401 or 403, or Google's 400 for a key it doesn't take), or the provider couldn't be asked
    (anything else)."""
    from atlas.harness.generate_content_transport import refuses_key

    assert chosen.base_url is not None, "a model server is checked by `model_server.check`"
    headers = key_headers(chosen, key.get_secret_value())
    try:
        async with httpx2.AsyncClient(transport=_http[0], timeout=15.0) as client:
            answer = await client.get(chosen.base_url + chosen.check_path, headers=headers)
    except httpx2.HTTPError as error:
        logger.warning("%s couldn't be asked about a key: %s", chosen.shown, type(error).__name__)
        return "unreached"
    if answer.status_code in (401, 403) or refuses_key(answer.status_code, answer.content):
        return "refused"
    return "works" if answer.status_code < 400 else "unreached"


def refused_words(chosen: Provider) -> str:
    return f"{chosen.shown} refused your key. Save a working one in {SETTINGS}."


NEEDS_KEY = f"Your plan runs on your own AI key, and none is saved yet. Add one in {SETTINGS}."
WONT_OPEN = (
    f"Your plan runs on your own AI key, and Atlas can't open the one saved. Save it again in"
    f" {SETTINGS}."
)
REFUSED = (401, 403)


class OwnModel:
    """One transport's view of the user's own key: read on every call, its client made again
    only when the key changes."""

    def __init__(
        self,
        database: sqlite3.Connection,
        profile: str,
        clock: Callable[[], datetime],
        *,
        atlas_key: bool,
        slot: _Slot = "primary",
    ) -> None:
        """`clock` dates the provider's refusal of the key; `atlas_key` says the key file holds
        Atlas's key for this transport's model (`model_keys.atlas_stands_in`). `slot` selects
        whether to prefer a dedicated background or subagent model key before falling back to
        primary."""
        self._database = database
        self._profile = profile
        self._clock = clock
        self._atlas_key = atlas_key
        self._slot = slot
        self.model_override: str | None = None
        self._made: tuple[tuple[_Slot, str, str, float], OwnTransport] | None
        self._made = None
        self._fast_made: tuple[tuple[str, str, float], OwnTransport] | None = None
        self._fast_refused: set[tuple[str, str, float]] = set()

    def local_compaction_cap(self) -> int | None:
        """Cap compaction at `LOCAL_MODEL_COMPACTION_CAP` when the active slot routes to a local
        model server; None for cloud models or when no usable own key is configured."""
        if self._slot == "subagent":
            sub = model_keys.saved_subagent(self._database)
            if sub is not None and sub.mode == "provider" and sub.refused_at is None:
                return LOCAL_MODEL_COMPACTION_CAP if sub.server is not None else None
        if self._slot == "background" or (
            self._slot == "side" and subscription_choice.chosen(self._database) is not None
        ):
            bg = model_keys.saved_background(self._database)
            if bg is not None and bg.refused_at is None:
                return LOCAL_MODEL_COMPACTION_CAP if bg.server is not None else None
        own, plan = model_keys.saved(self._database), model_keys.plan(self._database)
        if model_keys.use(plan, own, atlas_key=self._atlas_key) != "own-key" or own is None:
            return None
        return LOCAL_MODEL_COMPACTION_CAP if own.server is not None else None

    def transport(self) -> "OwnTransport | None":
        """The transport a call goes out on with the user's key; None for Atlas's own. Raises
        YourKeyNeeded on the own-key Plan when the user's key is missing or refused. With no
        gateway naming a Plan it never raises: sizing a call (`usable_tokens`) goes on with no key
        anywhere, and the call itself says what is missing (`responses_errors.no_key`)."""
        if self._slot == "subagent":
            sub = model_keys.saved_subagent(self._database)
            if sub is not None and sub.mode == "provider" and sub.refused_at is None:
                made: tuple[_Slot, str, str, float] = (
                    "subagent",
                    sub.provider,
                    sub.model,
                    sub.saved_at,
                )
                if self._made is None or self._made[0] != made:
                    opened = model_keys.opened_subagent(self._database)
                    if opened is not None:
                        self._made = (
                            made,
                            _transport(opened, self._profile, self._database, self._clock),
                        )
                if self._made is not None and self._made[0] == made:
                    return self._made[1]
        if self._slot == "background" or (
            self._slot == "side" and subscription_choice.chosen(self._database) is not None
        ):
            bg = model_keys.saved_background(self._database)
            if bg is not None and bg.refused_at is None:
                made = ("background", bg.provider, bg.model, bg.saved_at)
                if self._made is None or self._made[0] != made:
                    opened = model_keys.opened_background(self._database)
                    if opened is not None:
                        self._made = (
                            made,
                            _transport(opened, self._profile, self._database, self._clock),
                        )
                if self._made is not None and self._made[0] == made:
                    return self._made[1]
        own, plan = model_keys.saved(self._database), model_keys.plan(self._database)
        match model_keys.use(plan, own, atlas_key=self._atlas_key):
            case "atlas-key":
                return None
            case "needs-key" | "key-refused" if plan != "own-key":
                return None
            case "needs-key":
                raise YourKeyNeeded(NEEDS_KEY, cause="the profile's own model key isn't saved")
            case "key-refused":
                assert own is not None
                chosen = provider(own.provider)
                assert chosen is not None
                raise YourKeyNeeded(refused_words(chosen), cause="the profile's own key is refused")
            case "own-key":
                assert own is not None
        target_model = self.model_override or own.model
        made = ("primary", own.provider, target_model, own.saved_at)
        if self._made is None or self._made[0] != made:
            opened = model_keys.opened(self._database)
            if opened is None:
                if plan != "own-key":
                    return None
                raise YourKeyNeeded(WONT_OPEN, cause="the profile's own model key won't open")
            if self.model_override:
                opened = replace(opened, own=replace(opened.own, model=target_model))
            self._made = (made, _transport(opened, self._profile, self._database, self._clock))
        return self._made[1]

    async def stream(
        self, own: "OwnTransport", request: "ModelRequest", heard: Heard
    ) -> AsyncGenerator["StreamPart"]:
        """`own`'s stream of `request`. A key the provider refuses is kept as refused, so later
        calls wait for a new one, and the user is told in plain words whose key it was."""
        slot: _Slot = self._made[0][0] if self._made else "primary"
        saved = self._saved_for(slot)
        from atlas.harness import window_read

        prepared, marker = await window_read.for_server(request, saved.server if saved else None)
        if prepared is None:
            delta, done = window_read.private_answer()
            yield delta
            yield done
            return
        fast = self._fast_transport_for(request, slot, saved) if prepared is request else None
        if fast is not None:
            answered = False
            async for part in self._stream_fast(fast, request, heard, saved):
                answered = answered or _is_answer_part(part)
                yield part
            if answered:
                return
        try:
            parts = own.stream(prepared, heard=heard)
            reply = parts if prepared is request else window_read.answer(parts, marker)
            async for part in reply:
                yield part
        except ModelNotSetUp as error:
            raise self._wrap_not_set_up(error, slot, saved) from error
        except ModelError as error:
            from atlas.harness import image_fallback

            if image_fallback.is_fallback_error(error):
                raise
            server = saved.server if saved else None
            if server is None or (said := _server_says(error, server)) is None:
                raise
            raise said from error

    def _saved_for(self, slot: _Slot) -> model_keys.OwnKey | model_keys.SubagentProvider | None:
        if slot == "subagent":
            sub = model_keys.saved_subagent(self._database)
            return sub if sub is not None and sub.mode == "provider" else None
        if slot == "background":
            return model_keys.saved_background(self._database)
        return model_keys.saved(self._database)

    def _wrap_not_set_up(
        self,
        error: ModelNotSetUp,
        slot: _Slot,
        saved: model_keys.OwnKey | model_keys.SubagentProvider | None,
    ) -> ModelNotSetUp:
        if saved is None or (chosen := provider(saved.provider)) is None:
            return error
        if error.status in REFUSED:
            mark_refused = (
                model_keys.refused_subagent
                if slot == "subagent"
                else model_keys.refused_background
                if slot == "background"
                else model_keys.refused
            )
            mark_refused(
                self._database,
                str(error.cause),
                now=self._clock().timestamp(),
                saved_at=saved.saved_at,
            )
            said = refused_words(chosen)
        elif error.status == 402:
            said = (
                f"Your {chosen.shown} account is out of credit. Top it up, or save another"
                f" key in {SETTINGS}."
            )
        elif error.status == 429:
            said = str(error)
        else:
            said = (
                f"{chosen.shown} wouldn't take a call on your key. Try again later, or save"
                f" another key in {SETTINGS}."
            )
        stands_in = model_keys.atlas_stands_in(
            model_keys.plan(self._database), atlas_key=self._atlas_key
        )
        held = ModelNotSetUp if stands_in else YourKeyNeeded
        return held(said, cause=error.cause, status=error.status)

    async def _stream_fast(
        self,
        fast: tuple[tuple[str, str, float], "OwnTransport"],
        request: "ModelRequest",
        heard: Heard,
        saved: model_keys.OwnKey | model_keys.SubagentProvider | None,
    ) -> AsyncGenerator["StreamPart"]:
        from atlas.harness.openai_stream_events import CallTraced

        fast_key, fast_transport = fast
        yielded = False
        try:
            async for part in fast_transport.stream(request, heard=heard):
                if not isinstance(part, CallTraced):
                    yielded = True
                yield part
        except ModelError as error:
            if yielded or isinstance(error, ModelNotSetUp) or error.status not in (400, 404):
                raise
            logger.info(
                "fast side model %s unavailable on %s (status %s); falling back to %s",
                fast_key[1],
                fast_key[0],
                error.status,
                saved.model if saved else "primary",
            )
            self._fast_refused.add(fast_key)
            self._fast_made = None

    def _fast_transport_for(
        self,
        request: "ModelRequest",
        slot: _Slot,
        saved: model_keys.OwnKey | model_keys.SubagentProvider | None,
    ) -> tuple[tuple[str, str, float], "OwnTransport"] | None:
        if (
            self.model_override is not None
            or slot != "primary"
            or saved is None
            or not is_fast_side_call(request)
        ):
            return None
        chosen = provider(saved.provider)
        if chosen is None or not chosen.fast_model or chosen.fast_model == saved.model:
            return None
        fast_key = (saved.provider, chosen.fast_model, saved.saved_at)
        if fast_key in self._fast_refused:
            return None
        if self._fast_made is not None and self._fast_made[0] == fast_key:
            return fast_key, self._fast_made[1]
        opened = model_keys.opened(self._database)
        if opened is None:
            return None
        transport = transport_for(
            opened.own.provider,
            chosen.fast_model,
            opened.key.get_secret_value(),
            context=TransportContext(
                profile=self._profile, database=self._database, clock=self._clock
            ),
            server=opened.own.server,
        )
        self._fast_made = (fast_key, transport)
        return fast_key, transport


def _is_answer_part(part: "StreamPart") -> bool:
    from atlas.harness.openai_stream_events import CallTraced

    return not isinstance(part, CallTraced)


@dataclass(frozen=True)
class TransportContext:
    """Profile, database, and clock shared when building a direct provider transport."""

    profile: str
    database: sqlite3.Connection | None = None
    clock: Callable[[], datetime] = utc_now
    model_override: str | None = None


def transport_for(
    provider_name: ProviderName,
    model: str,
    key: str,
    *,
    context: TransportContext,
    server: ServerModel | None = None,
) -> "OwnTransport":
    """Build a direct provider transport (Responses, Messages, or generateContent) for a BYO
    provider key or local model server, reusing the same client setup as Language."""
    from atlas.harness.generate_content_transport import GenerateContentTransport
    from atlas.harness.openai_transport import OpenAITransport

    chosen = provider(provider_name)
    assert chosen is not None
    base_url = server.address if server else chosen.base_url
    assert base_url is not None
    budget = server.window if server and server.window else chosen.request_budget
    policy = config.execution_policy()
    idle = policy.model_server_idle_seconds if server else policy.model_idle_seconds
    timeout = httpx2.Timeout(idle, connect=policy.model_connect_seconds)
    route = _route(chosen, base_url, budget, server)
    if chosen.wire == "responses":
        http = llm_http_client(
            base_url=base_url, wire="responses", timeout=timeout, transport=_http[0]
        )
        return OpenAITransport(
            openai.AsyncOpenAI(
                api_key=key or NO_KEY,
                base_url=base_url,
                max_retries=0,
                timeout=timeout,
                http_client=http,
            ),
            model=model,
            profile=context.profile,
            database=context.database,
            own=route,
            clock=context.clock,
        )
    shape = OpenAITransport(
        None,
        model=model,
        profile=context.profile,
        database=context.database,
        own=route,
        clock=context.clock,
    )
    if chosen.wire == "generate-content":
        return GenerateContentTransport(
            llm_http_client(
                base_url=base_url, wire="generate-content", timeout=timeout, transport=_http[0]
            ),
            key=key,
            base_url=base_url,
            shape=shape,
            model=model,
            price=NOTHING,
            budget=chosen.request_budget,
            database=context.database,
            name=chosen.shown,
            clock=context.clock,
            busy_tries=chosen.busy_tries,
        )
    import anthropic

    from atlas.harness.messages_transport import MessagesTransport

    keyed: dict[str, Any] = (
        {"api_key": key} if chosen.key_header == "x-api-key" else {"auth_token": key}
    )
    client = anthropic.AsyncAnthropic(
        **keyed,
        base_url=base_url,
        max_retries=0,
        timeout=timeout,
        http_client=llm_http_client(
            base_url=base_url, wire="messages", timeout=timeout, transport=_http[0]
        ),
    )
    return MessagesTransport(
        client,
        shape=shape,
        model=model,
        price=NOTHING,
        budget=chosen.request_budget,
        database=context.database,
        name=chosen.shown,
        clock=context.clock,
        openrouter=chosen.name == "openrouter",
    )


def _transport(
    opened: OpenedKey, profile: str, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> "OwnTransport":
    return transport_for(
        opened.own.provider,
        opened.own.model,
        opened.key.get_secret_value(),
        context=TransportContext(profile=profile, database=database, clock=clock),
        server=opened.own.server,
    )


def _route(chosen: Provider, base_url: str, budget: int, server: ServerModel | None) -> OwnKeyRoute:
    api = replace(OWN_KEY_APIS[chosen.api], name=chosen.shown, base_url=base_url, key_name="")
    return OwnKeyRoute(api, NOTHING, budget, server)


def sent(
    chosen: Provider,
    model: str,
    request: "ModelRequest",
    profile: str,
    *,
    include_effort: bool = True,
) -> dict[str, Any]:
    """What a call of `request` to `model` on the user's key to `chosen` sends, as the call's
    transport writes it (`_transport`), but not streamed: the Responses API body, said again in
    the Messages API's or generateContent's words on those providers."""
    from atlas.harness.generate_content_transport import contents_request
    from atlas.harness.openai_transport import OpenAITransport

    assert chosen.base_url is not None, "a model server is tried by `model_server.check`"
    route = _route(chosen, chosen.base_url, chosen.request_budget, None)
    body = OpenAITransport(None, model=model, profile=profile, own=route).responses_body(
        request, include_effort=include_effort
    )
    summaries = request.reasoning_summary != "none"
    effort = request.effort if include_effort else None
    match chosen.wire:
        case "responses":
            return {key: value for key, value in body.items() if not isinstance(value, openai.Omit)}
        case "messages":
            from atlas.harness.messages_transport import messages_request

            return messages_request(
                body,
                effort=effort,
                summaries=summaries,
                openrouter=chosen.name == "openrouter",
            )
        case "generate-content":
            return contents_request(body, effort=effort, summaries=summaries)


def _server_says(error: ModelError, server: ServerModel) -> ModelError | None:
    if isinstance(error, ModelTooSlow):
        status: int | None = 408
    elif type(error) is ModelError:
        status = 500 if error.status is not None and error.status >= 500 else error.status
    else:
        return None
    if status not in _SERVER_SAYS:
        return None
    said, retryable = _SERVER_SAYS[status]
    address = server.address.removesuffix("/v1")
    return ModelError(said.format(address=address), status=status, retryable=retryable)


_SERVER_SAYS: dict[int | None, tuple[str, bool]] = {
    None: (
        "Atlas couldn't reach your model server at {address}. Check it's still running; Atlas"
        " tries again in a moment.",
        True,
    ),
    408: (
        "Your model server took too long to begin answering. On a computer without a graphics"
        " card a model can read Atlas's instructions for many minutes; a smaller model, or one"
        " on a computer with a graphics card, answers sooner.",
        False,
    ),
    400: (
        "Your model server refused Atlas's request. Its own window or log says why.",
        False,
    ),
    500: (
        "Your model server had a problem answering. Its own window or log says why; Atlas tries"
        " again in a moment.",
        True,
    ),
}


def key_headers(chosen: Provider, key: str) -> dict[str, str]:
    """The headers that carry `key` to `chosen`, as its API takes it."""
    match chosen.key_header:
        case "x-api-key":
            return {"x-api-key": key, "anthropic-version": _ANTHROPIC_VERSION}
        case "x-goog-api-key":
            return {"x-goog-api-key": key}
        case "bearer":
            return {"authorization": f"Bearer {key}"}
