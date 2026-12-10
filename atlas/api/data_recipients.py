"""Every company that can get some of what Atlas reads from a connected app under the settings
and keys it has now, with what each gets: the AI Atlas runs on; the one a call its subscription
won't take goes to (a picture, Auto Review off the subscription, a helper or video on a model of
its own); and each service the engine holds a key for. Connect Google's notice names them
(docs/adr/2026-12-08-connect-google-says-what-atlas-does-with-the-data-first.md)."""

import sqlite3
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from atlas import audio_models, config, image_models, video_models
from atlas.api.contracts.model_key import DataRecipient, RecipientName, SubscriptionName
from atlas.harness.model_apis import GEMINI, api_of
from atlas.integrations import blitz, perplexity_monitors, tavily, typesafe
from atlas.langfuse_config import langfuse_settings
from atlas.model_providers import PROVIDERS, ProviderName
from atlas.store import model_keys
from atlas.voice import speech_keys

EVERYTHING = "Everything Atlas reads, to do the work"
PICTURES = "Pictures, such as scanned PDF pages"
REVIEW = "The chat, to check an action before it runs"
HELPERS = "The work it hands to helpers"
VIDEOS = "Videos from your mail and Drive"

_SUBSCRIPTIONS: dict[SubscriptionName, ProviderName] = {"claude": "anthropic", "chatgpt": "openai"}

# Each service a call takes some of what Atlas read to, while the engine holds what it needs. A
# service with two entries gets each one's share while it is live.
_SERVICES: tuple[tuple[RecipientName, str, str, Callable[[], bool]], ...] = (
    (
        "typesafe",
        "TypeSafe",
        "Each new email and calendar or Drive change, to decide whether it needs you",
        lambda: config.secret(typesafe.KEY_NAME) is not None,
    ),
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
    ("blitz", "Blitz", "The people and companies it looks up", blitz.lookups_configured),
)
_PICTURES_MADE = (
    "Descriptions of pictures you ask it to make, and any pictures you give it to work from"
)
_TRACES = "A copy of each AI call, to trace Atlas's work"


def _add_media_recipients(
    database: sqlite3.Connection,
    add: Callable[[ProviderName | None, str], None],
    off_plan: Callable[[str], ProviderName | None],
    models: Mapping[str, str],
) -> None:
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
        and audio.provider.id in PROVIDERS
    ):
        add(audio.provider.id, "Audio files it listens to")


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
    models = config.subagent_models()
    for kind, model in models.items():
        if kind in config.VIDEO_MODELS or (on and model == main):
            continue
        add(off_plan(_helper_model(model, main)), HELPERS)
    _add_media_recipients(database, add, off_plan, models)
    for name, shown, gets, live in _SERVICES:
        if live():
            _join(found, name, shown, gets)
    if (image := image_models.in_use()) is not None:
        _join(found, image.provider.id, image.provider.name, _PICTURES_MADE)
    if traces := langfuse_settings():
        _join(found, "langfuse", f"Langfuse at {urlsplit(traces.address).hostname}", _TRACES)
    return list(found.values())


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
