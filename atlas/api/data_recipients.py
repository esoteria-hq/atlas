"""Every company that can get some of what Atlas reads from a connected app under the settings
and keys it has now, with what each gets: the AI Atlas runs on; the one a call its subscription
won't take goes to (a picture, Auto Review off the subscription, a helper or video on a model of
its own); and each service the engine holds a key for. Connect Google's notice names them
(docs/adr/2026-12-08-connect-google-says-what-atlas-does-with-the-data-first.md)."""

import sqlite3
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from atlas import (
    audio_models,
    config,
    config_decision,
    config_embeddings,
    decision_models,
    image_models,
    video_models,
)
from atlas.api.contracts.model_key import (
    DataRecipient,
    GoogleDataRule,
    RecipientName,
    SubscriptionName,
)
from atlas.embedding_models import CloudEmbeddingModel
from atlas.harness.model_apis import GEMINI, api_of
from atlas.integrations import perplexity_monitors, tavily, typesafe
from atlas.langfuse_config import langfuse_settings
from atlas.model_providers import (
    GOOGLE_DATA_BLOCKED,
    PROVIDERS,
    SUBSCRIPTION_OPT_OUT_URLS,
    ProviderName,
)
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.voice import speech_keys

EVERYTHING = "Everything Atlas reads, to do the work"
PICTURES = "Pictures, such as scanned PDF pages"
REVIEW = "The chat, to check an action before it runs"
BACKGROUND = "Background work and quick lookups"
HELPERS = "The work it hands to helpers"
VIDEOS = "Videos from your mail and Drive"
DECISION = "Each new email and calendar or Drive change, to decide whether it needs you"
EMBEDDINGS = "Past chats and Rolodex pages, to search and match skills"

_SUBSCRIPTIONS: dict[SubscriptionName, ProviderName] = {"claude": "anthropic", "chatgpt": "openai"}
_DECISION_RECIPIENTS: dict[str, tuple[RecipientName, str]] = {
    "openai": ("openai", "OpenAI"),
    "anthropic": ("anthropic", "Anthropic"),
    "perplexity": ("perplexity", "Perplexity"),
    "openrouter": ("openrouter", "OpenRouter"),
    "gemini": ("gemini", "Gemini"),
    "deepseek": ("deepseek", "DeepSeek"),
}

# Each service a call takes some of what Atlas read to, while the engine holds what it needs. A
# service with two entries gets each one's share while it is live.
_SERVICES: tuple[tuple[RecipientName, str, str, Callable[[], bool]], ...] = (
    (
        "deepgram",
        "Deepgram",
        "The sound of videos, replies it reads aloud, and names of people from your mail and"
        " calendar, to hear them as you speak",
        lambda: speech_keys.deepgram_key() is not None,
    ),
    (
        "tavily",
        "Tavily",
        "What it searches the web for, and pages it reads",
        tavily.web_search_configured,
    ),
    (
        "perplexity",
        "Perplexity",
        "What its routines watch the web for",
        lambda: config.secret(perplexity_monitors.KEY_NAME) is not None,
    ),
    (
        "perplexity",
        "Perplexity",
        "What it searches the web for",
        lambda: (
            tavily.web_search_configured()
            and config.secret(perplexity_monitors.KEY_NAME) is not None
        ),
    ),
)
_PICTURES_MADE = (
    "Descriptions of pictures you ask it to make, and any pictures you give it to work from"
)
_TRACES = "A copy of each AI call, to trace Atlas's work"


def _add_decision_recipient(
    database: sqlite3.Connection,
    found: dict[RecipientName, DataRecipient],
) -> None:
    dm = config_decision.decision_model()
    if dm.provider == "off" or dm.provider == "llm" or dm.provider == "local":
        return
    if dm.provider in ("auto", "typesafe"):
        if config.secret(typesafe.KEY_NAME) is not None:
            _join(found, "typesafe", "TypeSafe", DECISION)
        return
    spec = decision_models.spec_of(dm.provider)
    named = _DECISION_RECIPIENTS.get(dm.provider)
    if spec is None or named is None:
        return
    own = model_keys.saved(database)
    reuses_own = (
        spec.language_provider_id is not None
        and own is not None
        and own.provider == spec.language_provider_id
        and own.refused_at is None
    )
    if decision_models.key_for(spec) or reuses_own:
        _join(found, named[0], named[1], DECISION)


def _add_media_recipients(
    database: sqlite3.Connection,
    add: Callable[[ProviderName | None, str], None],
    found: dict[RecipientName, DataRecipient],
    off_plan: Callable[[str], ProviderName | None],
    models: Mapping[str, str],
) -> None:
    if (bg := model_keys.saved_background(database)) is not None and bg.refused_at is None:
        add(bg.provider, BACKGROUND)
    if (
        (sub := model_keys.saved_subagent(database)) is not None
        and sub.mode == "provider"
        and sub.refused_at is None
    ):
        add(sub.provider, HELPERS)
    if video_models.chosen() is not None:
        if (video := video_models.in_use()) is not None and video.provider.id != "model-server":
            add(video.provider.id, VIDEOS)
    elif config.watches_videos():
        for kind in config.VIDEO_MODELS:
            add(off_plan(models[kind]), VIDEOS)
    if (
        audio_models.chosen() is not None
        and (audio := audio_models.in_use()) is not None
        and audio.provider.id != "model-server"
    ):
        _join(found, audio.provider.id, audio.provider.name, "Audio files it listens to")
    emb = config_embeddings.active_embedding_model()
    if isinstance(emb, CloudEmbeddingModel):
        _join(found, emb.provider.id, emb.provider.name, EMBEDDINGS)


def _google_data_policy(
    recipient: DataRecipient, *, on: SubscriptionName | None
) -> tuple[GoogleDataRule, str | None]:
    if recipient.name in GOOGLE_DATA_BLOCKED:
        return "blocked", None
    if recipient.runs_atlas and on is not None and on in SUBSCRIPTION_OPT_OUT_URLS:
        return "confirm_opt_out", SUBSCRIPTION_OPT_OUT_URLS[on]
    return "allowed", None


def recipients(
    database: sqlite3.Connection, *, on: SubscriptionName | None, atlas_key: bool
) -> list[DataRecipient]:
    """Who can get what Atlas reads, the AI it runs on first. `atlas_key`: whether the key file
    holds Atlas's key for its own model."""
    own, plan = model_keys.saved(database), model_keys.plan(database)
    main = config.language_model().model

    def off_plan(model: str) -> ProviderName | None:
        """The company a call on `model` goes to when no subscription takes it."""
        has_key = atlas_key if model == main else config.secret(api_of(model).key_name) is not None
        match model_keys.use(plan, own, atlas_key=has_key):
            case "own-key" | "key-refused":
                assert own is not None
                return own.provider
            case "atlas-key":
                return _provider(config.model_api(model))
            case "needs-key":
                return None

    found: dict[RecipientName, DataRecipient] = {}

    def add(name: ProviderName | None, gets: str, *, runs_atlas: bool = False) -> None:
        if name is not None:
            _join(found, name, PROVIDERS[name].shown, gets, runs_atlas=runs_atlas)

    add(_SUBSCRIPTIONS[on] if on else off_plan(main), EVERYTHING, runs_atlas=True)
    if on:
        add(off_plan(main), PICTURES)
    else:
        add(off_plan(config.reviewer_model().model), REVIEW)
    if (
        on is not None
        and (backup := waterfall_store.backup(database)) is not None
        and backup.name != on
    ):
        add(
            _SUBSCRIPTIONS[backup.name],
            "Backup AI when your primary subscription hits its limit",
        )
    models = config.subagent_models()
    for kind, model in models.items():
        if kind in config.VIDEO_MODELS or (on and model == main):
            continue
        add(off_plan(_helper_model(model, main)), HELPERS)
    _add_media_recipients(database, add, found, off_plan, models)
    _add_decision_recipient(database, found)
    for name, shown, gets, live in _SERVICES:
        if live():
            _join(found, name, shown, gets)
    if (image := image_models.in_use()) is not None:
        _join(found, image.provider.id, image.provider.name, _PICTURES_MADE)
    if traces := langfuse_settings():
        _join(found, "langfuse", f"Langfuse at {urlsplit(traces.address).hostname}", _TRACES)
    return [
        each.model_copy(update={"google_data": rule, "opt_out_url": url})
        for each in found.values()
        for rule, url in (_google_data_policy(each, on=on),)
    ]


def google_blocked_reason(
    database: sqlite3.Connection, *, on: SubscriptionName | None, atlas_key: bool
) -> str | None:
    """Why Connect Google cannot start under the active AI providers, or None when allowed."""
    blocked = [
        each.shown
        for each in recipients(database, on=on, atlas_key=atlas_key)
        if each.google_data == "blocked"
    ]
    if not blocked:
        return None
    names = ", ".join(blocked)
    return (
        f"Google's user data policy doesn't allow sending Google data to {names}, whose standard"
        " API doesn't guarantee no model training. Switch to"
        " OpenAI, Anthropic, OpenRouter"  # allow-word: internals
        " (no-training routing), a local model server, or a Claude or ChatGPT subscription in"
        " Settings › Models › Language."
    )


def _provider(api: str) -> ProviderName | None:
    return next((name for name in PROVIDERS if name == api), None)


def _helper_model(model: str, main: str) -> str:
    """The model a helper runs on: its own, while Atlas holds that model's key (`Agent._model_of`),
    else Atlas's."""
    api = api_of(model)
    if api is GEMINI or api == api_of(main) or config.secret(api.key_name):
        return model
    return main


def _join(
    found: dict[RecipientName, DataRecipient],
    name: RecipientName,
    shown: str,
    gets: str,
    *,
    runs_atlas: bool = False,
) -> None:
    """One line a company: what it gets added to its line, unless it gets everything already."""
    kept = found.get(name)
    if kept is None:
        found[name] = DataRecipient(name=name, shown=shown, gets=gets, runs_atlas=runs_atlas)
    elif not kept.runs_atlas and gets.lower() not in kept.gets.lower():
        found[name] = kept.model_copy(update={"gets": f"{kept.gets}; {gets[0].lower()}{gets[1:]}"})
