"""The user's own model key on the way out: whose key a profile's model call goes out on
(`model_keys.use`), the transport that carries it on the user's (the Responses API's for OpenAI,
DeepSeek and Kimi, with each API's own differences; the Messages API's for Anthropic and
OpenRouter; generateContent's for Gemini, `model_providers`), what the user is told when the key
is missing or refused, and the one cheap call that checks a key as it is saved
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md).

A call on the user's key costs Esoteria nothing, so it is priced at nothing: its tokens are kept,
its cost is the user's provider's to bill."""

import logging
import sqlite3
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal

import anthropic
import httpx2
import openai
from pydantic import SecretStr

from atlas import config
from atlas.harness.model_apis import MODEL_APIS, ModelApi
from atlas.harness.model_call_limits import Heard
from atlas.harness.model_errors import ModelNotSetUp, YourKeyNeeded
from atlas.harness.pricing import Price
from atlas.model_providers import Provider, provider
from atlas.store import model_keys
from atlas.store.model_keys import OpenedKey

if TYPE_CHECKING:
    from atlas.harness.generate_content_transport import GenerateContentTransport
    from atlas.harness.messages_transport import MessagesTransport
    from atlas.harness.openai_transport import ModelRequest, OpenAITransport, StreamPart

    # The transport a call on the user's key goes out on, by the provider's API.
    type OwnTransport = OpenAITransport | MessagesTransport | GenerateContentTransport

logger = logging.getLogger(__name__)

# What a call on the user's own key costs Esoteria.
NOTHING = Price(
    input=Decimal(0),
    cached=Decimal(0),
    cache_write=Decimal(0),
    output=Decimal(0),
    long_context_above=10**9,
    long_context_input=Decimal(1),
    long_context_output=Decimal(1),
)
# Settings › Model, where the user saves their key, as the user's words name it.
SETTINGS = "Settings › Model"
_ANTHROPIC_VERSION = "2023-06-01"
# The HTTP every call on the user's key and every key check goes through; None: the network.
# Only tests and the scripted own-key fixture set it.
_http: list[httpx2.AsyncBaseTransport | None] = [None]


def use_http(transport: httpx2.AsyncBaseTransport | None) -> None:
    """Send every call on the user's own key, and every key check, through `transport`."""
    _http[0] = transport


@dataclass(frozen=True)
class OwnKeyRoute:
    """What a Responses API transport of the user's own model takes in place of models.yaml's."""

    api: ModelApi
    price: Price
    budget: int


type Checked = Literal["works", "refused", "unreached"]


async def check_key(chosen: Provider, key: SecretStr) -> Checked:
    """One free read with `key` (the provider's `check_path`): it works, the provider refused it
    (401 or 403, or Google's 400 for a key it doesn't take), or the provider couldn't be asked
    (anything else)."""
    from atlas.harness.generate_content_transport import refuses_key

    headers = _key_headers(chosen, key.get_secret_value())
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
# The statuses of a provider refusing the key itself: not signed in, or not allowed.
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
    ) -> None:
        """`clock` dates the provider's refusal of the key; `atlas_key` says the key file holds
        Atlas's key for this transport's model (`model_keys.atlas_stands_in`)."""
        self._database = database
        self._profile = profile
        self._clock = clock
        self._atlas_key = atlas_key
        self._made: tuple[tuple[str, str, float], OwnTransport] | None
        self._made = None

    def transport(self) -> "OwnTransport | None":
        """The transport a call goes out on with the user's key; None for Atlas's own. Raises
        YourKeyNeeded on the own-key Plan when the user's key is missing or refused. With no
        gateway naming a Plan it never raises: sizing a call (`usable_tokens`) goes on with no key
        anywhere, and the call itself says what is missing (`responses_errors.no_key`)."""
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
        made = (own.provider, own.model, own.saved_at)
        if self._made is None or self._made[0] != made:
            opened = model_keys.opened(self._database)
            if opened is None:
                if plan != "own-key":
                    # Atlas's own key stands in, as for a refused key on this Plan.
                    return None
                raise YourKeyNeeded(WONT_OPEN, cause="the profile's own model key won't open")
            self._made = (made, _transport(opened, self._profile, self._database, self._clock))
        return self._made[1]

    async def stream(
        self, own: "OwnTransport", request: "ModelRequest", heard: Heard
    ) -> AsyncGenerator["StreamPart"]:
        """`own`'s stream of `request`. A key the provider refuses is kept as refused, so later
        calls wait for a new one, and the user is told in plain words whose key it was."""
        saved = model_keys.saved(self._database)
        try:
            async for part in own.stream(request, heard=heard):
                yield part
        except ModelNotSetUp as error:
            if saved is None or (chosen := provider(saved.provider)) is None:
                raise
            if error.status in REFUSED:
                model_keys.refused(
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
                # A model the provider's free tier doesn't include: its words name it.
                said = str(error)
            else:
                said = (
                    f"{chosen.shown} wouldn't take a call on your key. Try again later, or save"
                    f" another key in {SETTINGS}."
                )
            # Where Atlas's key can't stand in the run waits on the user; else the next call goes
            # out on Atlas's key instead.
            stands_in = model_keys.atlas_stands_in(
                model_keys.plan(self._database), atlas_key=self._atlas_key
            )
            held = ModelNotSetUp if stands_in else YourKeyNeeded
            raise held(said, cause=error.cause, status=error.status) from error


def _transport(
    opened: OpenedKey, profile: str, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> "OwnTransport":
    from atlas.harness.generate_content_transport import GenerateContentTransport
    from atlas.harness.messages_transport import MessagesTransport
    from atlas.harness.openai_transport import OpenAITransport

    chosen = provider(opened.own.provider)
    assert chosen is not None
    key, model = opened.key.get_secret_value(), opened.own.model
    policy = config.execution_policy()
    timeout = httpx2.Timeout(policy.model_idle_seconds, connect=policy.model_connect_seconds)
    http = httpx2.AsyncClient(transport=_http[0], timeout=timeout) if _http[0] else None
    api = replace(MODEL_APIS[chosen.api], name=chosen.shown, base_url=chosen.base_url, key_name="")
    shape = OpenAITransport(
        openai.AsyncOpenAI(
            api_key=key, base_url=chosen.base_url, max_retries=0, timeout=timeout, http_client=http
        ),
        model=model,
        profile=profile,
        database=database,
        own=OwnKeyRoute(api, NOTHING, chosen.request_budget),
    )
    if chosen.wire == "responses":
        return shape
    if chosen.wire == "generate-content":
        return GenerateContentTransport(
            httpx2.AsyncClient(transport=_http[0], timeout=timeout),
            key=key,
            base_url=chosen.base_url,
            shape=shape,
            model=model,
            price=NOTHING,
            budget=chosen.request_budget,
            database=database,
            name=chosen.shown,
            clock=clock,
        )
    keyed: dict[str, Any] = (
        {"api_key": key} if chosen.key_header == "x-api-key" else {"auth_token": key}
    )
    client = anthropic.AsyncAnthropic(
        **keyed, base_url=chosen.base_url, max_retries=0, timeout=timeout, http_client=http
    )
    return MessagesTransport(
        client,
        shape=shape,
        model=model,
        price=NOTHING,
        budget=chosen.request_budget,
        database=database,
        name=chosen.shown,
    )


def _key_headers(chosen: Provider, key: str) -> dict[str, str]:
    match chosen.key_header:
        case "x-api-key":
            return {"x-api-key": key, "anthropic-version": _ANTHROPIC_VERSION}
        case "x-goog-api-key":
            return {"x-goog-api-key": key}
        case "bearer":
            return {"authorization": f"Bearer {key}"}
