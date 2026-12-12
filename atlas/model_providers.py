"""The model providers a user can bring their own key to, one row each: how Atlas reaches the
provider's API with that key, the call that checks a key, and the models Settings › Language offers
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md)."""

from dataclasses import dataclass
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit

type ProviderName = Literal[
    "openai", "anthropic", "openrouter", "deepseek", "kimi", "gemini", "model-server"
]
# The API a provider's calls go through: the Responses API's transport, the Messages API's, or
# Gemini's generateContent.
type ModelWire = Literal["responses", "messages", "generate-content"]
# The Model API whose differences from OpenAI's a provider's Responses calls take
# (`harness.model_apis.MODEL_APIS`). A Messages API provider's calls are written as OpenAI's
# first, then said again as a Messages request.
type ResponsesApi = Literal["openai", "kimi", "deepseek", "server"]
# How the key rides a request: `Authorization: Bearer`, Anthropic's `x-api-key`, or Google's
# `x-goog-api-key` (never the `key=` query, which a log of the address would keep).
type KeyHeader = Literal["bearer", "x-api-key", "x-goog-api-key"]
# How a provider's model list reads (`harness.model_lists`): OpenAI's `data` of ids, which
# DeepSeek and Kimi copy; Anthropic's, with names and dates; OpenRouter's, naming each model's
# parameters; Gemini's `models`, naming each one's calls.
type ModelListShape = Literal["openai", "anthropic", "openrouter", "gemini"]
# How much the user's chat sends its model up front: Atlas's whole prompt and the chat's
# always-sent tools, or the slim prompt and the chat's core tools, every other tool found with
# GetDynamicTools, for a model the user runs on their own computer, which without a graphics card
# reads a prompt at tens of tokens a second
# (docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md).
type PromptSize = Literal["full", "slim"]

# Direct API providers that cannot receive Google Workspace data under Google's Limited Use policy:
# DeepSeek's standard API trains on inputs with no self-serve ZDR, Gemini's free tier trains and
# cannot be told apart from a paid key by Atlas, and Kimi's ZDR is enterprise-only.
GOOGLE_DATA_BLOCKED: frozenset[str] = frozenset({"deepseek", "gemini", "kimi"})
# Where users on consumer subscriptions turn off model training before connecting Google.
SUBSCRIPTION_OPT_OUT_URLS: dict[str, str] = {
    "claude": "https://claude.ai/settings/data-privacy-controls",
    "chatgpt": "https://chatgpt.com/#settings/DataControls",
}
# OpenRouter provider routing preference that refuses upstream hosts logging or training on inputs.
OPENROUTER_NO_TRAINING_PROVIDER: dict[str, str] = {"data_collection": "deny"}


# The models Settings offers for the user's own server, by Ollama's names, the first its default,
# each with the window it was trained for (its GGUF header); each calls tools and fits a laptop.
SERVER_MODELS: dict[str, int] = {
    "qwen3:4b": 262_144,
    "ministral-3:3b": 262_144,
    "llama3.1:8b": 131_072,
}


@dataclass(frozen=True)
class BusyTries:
    """The calls Atlas makes, the first included, while the model answers that it is too busy
    (Google's 503 "high demand"), where each costs the user: Google's free tier counts them
    against its day's requests."""

    # A run's call, before a chat pauses as stuck (`task_progress.defer`).
    run: int
    # A call beside a run: a chat's title, compression's summary, a quantum's closing call.
    side: int


@dataclass(frozen=True)
class Provider:
    name: ProviderName
    # How the user and the logs name it: "Your Anthropic key was refused".
    shown: str
    wire: ModelWire
    api: ResponsesApi
    # None: the user's own server, at the address they typed (`ServerModel.address`).
    base_url: str | None
    key_header: KeyHeader
    # A free read that answers 401 for a key the provider doesn't take, under `base_url`.
    check_path: str
    # Atlas's suggestions, the first the one it recommends, offered while the provider's own list
    # can't be read (`harness.model_lists`); the user may type another.
    models: tuple[str, ...]
    # The input tokens a call may carry before its answer, for a model Atlas has no budget of:
    # conservative, below the smallest window of the models offered; for a model server, when
    # it didn't say its model's window.
    request_budget: int
    # Where the user makes a key, shown beside the key box; None: no key is needed.
    keys_page: str | None
    # What the provider's free tier gives and asks, said beside the key box, when every model
    # offered is free on it; None: it has none.
    free_tier: str | None = None
    # Fewer tries than Atlas's own model gets while the model is too busy; None: as many.
    busy_tries: BusyTries | None = None
    # What the user's chat sends up front on the provider's models.
    prompt: PromptSize = "full"
    # Where the provider lists the models the key may call, under `base_url`; None: `check_path`.
    models_path: str | None = None
    # Public unauthenticated model list path under `base_url` when the provider exposes one.
    public_models_path: str | None = None
    list_shape: ModelListShape = "openai"
    # Words in the names of listed models that aren't chat models calling tools, lowercase.
    not_chat: tuple[str, ...] = ()
    # Fast sibling model for lightweight side calls (chat titles, status lines); None uses the
    # user's chosen model.
    fast_model: str | None = None

    @property
    def default_model(self) -> str:
        return self.models[0]


PROVIDERS: dict[ProviderName, Provider] = {
    "openai": Provider(
        "openai",
        "OpenAI",
        "responses",
        "openai",
        "https://api.openai.com/v1",
        "bearer",
        "/models",
        ("gpt-6-luna", "gpt-5.6-luna"),
        350_000,
        "https://platform.openai.com/api-keys",
        # developers.openai.com/api/reference/resources/models/methods/list, read 2026-12-05:
        # the list gives each model's id, date and owner, nothing of what it can do. Its model
        # pages (developers.openai.com/api/docs/models/all) leave function calling out of these
        # families: images, embeddings, moderation, speech and transcription, the realtime and
        # live audio models, search and deep research, computer use, the legacy completions
        # models, video, and o1-mini.
        not_chat=(
            "image",
            "embedding",
            "moderation",
            "tts",
            "transcribe",
            "whisper",
            "realtime",
            "audio",
            "gpt-live",
            "search",
            "deep-research",
            "computer-use",
            "babbage",
            "davinci",
            "instruct",
            "sora",
            "o1-mini",
        ),
    ),
    "anthropic": Provider(
        "anthropic",
        "Anthropic",
        "messages",
        "openai",
        "https://api.anthropic.com",
        "x-api-key",
        "/v1/models",
        ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"),
        900_000,
        "https://platform.claude.com/settings/keys",
        # platform.claude.com/docs/en/api/models-list, read 2026-12-05: up to 1,000 a page,
        # newest first, each with its name, date and lifecycle; every Claude model calls tools.
        models_path="/v1/models?limit=1000",
        list_shape="anthropic",
        fast_model="claude-haiku-5-5",
    ),
    # openrouter.ai/docs: its Anthropic-compatible Messages surface at /api/v1/messages, keyed
    # with a Bearer token, reaches any model it routes to; /api/v1/key reads the key itself.
    "openrouter": Provider(
        "openrouter",
        "OpenRouter",
        "messages",
        "openai",
        "https://openrouter.ai/api",
        "bearer",
        "/v1/key",
        ("anthropic/claude-sonnet-5.5", "anthropic/claude-opus-5.5"),
        120_000,
        "https://openrouter.ai/settings/keys",
        # openrouter.ai/docs/api/api-reference/models (list models filtered by user provider
        # preferences), read 2026-12-05: the models this key may reach under its own settings,
        # each naming the request parameters it takes.
        models_path="/v1/models/user",
        public_models_path="/v1/models",
        list_shape="openrouter",
    ),
    # DeepSeek's GET /models answers 401 for a key it doesn't take; both models take its Responses
    # API.
    "deepseek": Provider(
        "deepseek",
        "DeepSeek",
        "responses",
        "deepseek",
        "https://api.deepseek.com",
        "bearer",
        "/models",
        ("deepseek-flash", "deepseek-v4-pro"),
        900_000,
        "https://platform.deepseek.com/api_keys",
        # api-docs.deepseek.com/quick_start/pricing, read 2026-12-05: each model it lists calls
        # tools.
        fast_model="deepseek-flash",
    ),
    # Kimi takes keys from platform.kimi.ai (not platform.kimi.com); K3.1's window is 1,048,576
    # tokens.
    "kimi": Provider(
        "kimi",
        "Kimi",
        "responses",
        "kimi",
        "https://api.moonshot.ai/v1",
        "bearer",
        "/models",
        ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"),
        900_000,
        "https://platform.kimi.ai/console/api-keys",
        # platform.kimi.ai/docs/api/list-models, read 2026-12-05: each model's date and window,
        # and no word on tools; Save's try refuses one that takes none (`model_tries`).
        fast_model="kimi-k3.1-pro-highspeed",
    ),
    # Google gives anyone a key with a free daily allowance; GET /models answers a key it doesn't
    # take with a 400 `API_KEY_INVALID`. The budget is far below the 1M windows, as the free tier
    # counts tokens a minute; gemini-3.8-flash allows only 20 calls a day, so flash-lite comes
    # first.
    "gemini": Provider(
        "gemini",
        "Gemini",
        "generate-content",
        "openai",
        "https://generativelanguage.googleapis.com/v1beta",
        "x-goog-api-key",
        "/models",
        ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"),
        200_000,
        "https://aistudio.google.com/apikey",
        "Free up to Google's limits on calls a minute and a day. On the free tier, Google may use"
        " what Atlas sends to improve its products.",
        BusyTries(run=2, side=1),
        # aistudio.google.com/api-reference/models/list-models, read 2026-12-05: up to 1,000 a
        # page, each naming the calls it takes. Its model pages say these take generateContent
        # without function calling, or only through the Live API: speech, pictures, embeddings,
        # music, live audio.
        models_path="/models?pageSize=1000",
        list_shape="gemini",
        not_chat=(
            "tts",
            "image",
            "imagen",
            "embedding",
            "live",
            "native-audio",
            "transcribe",
            "lyria",
            "veo",
            "aqa",
        ),
        fast_model="gemini-3.5-flash-lite",
    ),
    # The user's own server: Ollama (0.13.3+), LM Studio (0.3.29+), llama-server and vLLM serve the
    # Responses API at /v1, stateless with `store: false`; most take no key.
    "model-server": Provider(
        "model-server",
        "Your model server",
        "responses",
        "server",
        None,
        "bearer",
        "/models",
        tuple(SERVER_MODELS),
        131_072,
        None,
        prompt="slim",
    ),
}


def provider(name: str) -> Provider | None:
    """The provider `name` names; None for one Atlas doesn't take a key to."""
    return next((each for each in PROVIDERS.values() if each.name == name), None)


@dataclass(frozen=True)
class ServerModel:
    """The user's model on their own server, as its check found it (`harness.model_server`)."""

    # The address that served its model list, `/v1` included when it did: the Responses API is
    # at `<address>/responses`.
    address: str
    # The tokens the server runs the model with; None: it didn't say.
    window: int | None
    # Whether it answered a small request with a tool call: without, Atlas can chat but not act.
    acts: bool
    # Whether it takes pictures (Ollama names `vision` among a model's capabilities).
    sees: bool


class AddressRefused(ValueError):
    """The server's address can't be used as typed; the message says why, in the user's words."""


@dataclass(frozen=True)
class ServerAddress:
    """A model server's address as Atlas keeps it, and whether it is this computer's own."""

    url: str
    on_this_computer: bool

    @property
    def exposed(self) -> bool:
        """What goes to it crosses the network unencrypted: plain http to another computer."""
        return self.url.startswith("http://") and not self.on_this_computer


def server_address(typed: str) -> ServerAddress:
    """The address of the user's own model server as typed: http assumed when no scheme is, kept
    without a trailing slash. Raises AddressRefused, in the user's words, for another scheme, no
    host, a sign-in or a query in it (a token there would be kept and logged with the address),
    a space or a port out of range."""
    typed = typed.strip()
    if any(c.isspace() for c in typed):
        raise AddressRefused("Type the address on one line with no spaces.")
    if typed and "://" not in typed:
        typed = f"http://{typed}"
    try:
        parts = urlsplit(typed)
        port = parts.port
    except ValueError:
        raise AddressRefused(
            "That address's port isn't a number Atlas can reach. Use the one your server prints,"
            " such as 11434 for Ollama."
        ) from None
    if not typed or not parts.hostname:
        raise AddressRefused(
            "Type the address of your model server, such as http://localhost:11434 for Ollama."
        )
    if parts.scheme not in ("http", "https"):
        raise AddressRefused("Use an address starting with http:// or https://.")
    if parts.username is not None or parts.password is not None:
        raise AddressRefused(
            "Leave the sign-in out of the address. If your server asks for a key, put it in the"
            " key box."
        )
    if parts.query or parts.fragment or typed.endswith(("?", "#")):
        raise AddressRefused(
            "Leave anything after ? or # out of the address. If your server asks for a key, put"
            " it in the key box."
        )
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    url = f"{parts.scheme}://{host}{f':{port}' if port is not None else ''}{parts.path}"
    return ServerAddress(url.rstrip("/"), on_this_computer=_this_computer(host))


def _this_computer(host: str) -> bool:
    name = host.strip("[]").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return ip_address(name).is_loopback
    except ValueError:
        return False
