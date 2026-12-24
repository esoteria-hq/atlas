"""Model setup cards over the socket: `model_setup_card.list`, `model_setup_card.not_now`, and
`model_setup_card.save_key`, the `model_setup.card` event, and automatic chat resume once a model
for that capability is configured (from the card or from Settings › Models)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from atlas import audio_models, image_models, provider_keys, video_models
from atlas.api.contracts.model_setup_cards import (
    ModelCapability,
    ModelSetupCard,
    ModelSetupCardListParams,
    ModelSetupCardListResult,
    ModelSetupCardNotNowParams,
    ModelSetupCardNotNowResult,
    ModelSetupCardPayload,
    ModelSetupCardSaveKeyParams,
    ModelSetupCardSaveKeyResult,
    ModelSetupProvider,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.live_sessions import CorrectionRefused, LiveSessions
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness.agent import Agent
from atlas.integrations import audio_providers, image_providers, video_providers
from atlas.store import model_setup_cards, tasks
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _providers_for(capability: ModelCapability) -> list[ModelSetupProvider]:
    if capability == "image":
        return [
            ModelSetupProvider(
                id=model.provider.id,
                name=model.provider.name,
                model=model.model,
                keys_at=model.provider.keys_at,
                key_from=provider_keys.where(model.provider.key),
            )
            for model in image_models.CHOICES
        ]
    if capability == "video":
        return [
            ModelSetupProvider(
                id=model.provider.id,
                name=model.provider.name,
                model=model.model,
                keys_at=model.provider.keys_at or "",
                key_from=provider_keys.where(model.provider.key) if model.provider.key else None,
            )
            for model in video_models.CLOUD_CHOICES
        ]
    return [
        ModelSetupProvider(
            id=model.provider.id,
            name=model.provider.name,
            model=model.model,
            keys_at=model.provider.keys_at or "",
            key_from=provider_keys.where(model.provider.key) if model.provider.key else None,
        )
        for model in audio_models.CLOUD_CHOICES
    ]


def _active_label(capability: ModelCapability) -> str:
    if capability == "image":
        active = image_models.in_use()
        return f"{active.provider.name} · {active.model or active.name}" if active else ""
    if capability == "video":
        active_video = video_models.in_use()
        if active_video is None:
            return ""
        return f"{active_video.provider.name} · {active_video.model or active_video.name}"
    active_audio = audio_models.in_use()
    if active_audio is None:
        return ""
    return f"{active_audio.provider.name} · {active_audio.model or active_audio.name}"


def view(card: model_setup_cards.ModelSetupCard) -> ModelSetupCard:
    providers = _providers_for(card.capability) if card.state == "waiting" else []
    reusable = next((each for each in providers if each.key_from is not None), None)
    return ModelSetupCard(
        id=card.id,
        session_id=card.session_id,
        tool_call_id=card.tool_call_id,
        capability=card.capability,
        name=card.name,
        why=card.why,
        state=card.state,
        asked_at=card.asked_at,
        configured_label=card.configured_label,
        reusable_provider=reusable,
        providers=providers,
    )


def asked_by(database: sqlite3.Connection) -> Callable[[str, str], ModelSetupCard | None]:
    """The Model setup card a tool call asked for, by session and call id."""

    def asked(session_id: str, call_id: str) -> ModelSetupCard | None:
        card = model_setup_cards.of_call(database, session_id, call_id)
        return view(card) if card else None

    return asked


async def list_cards(
    connection: RpcConnection, params: ModelSetupCardListParams
) -> ModelSetupCardListResult:
    return ModelSetupCardListResult(
        cards=[
            view(card)
            for card in model_setup_cards.of_session(connection.database, params.session_id)
        ]
    )


async def not_now(
    connection: RpcConnection, params: ModelSetupCardNotNowParams
) -> ModelSetupCardNotNowResult:
    database, now = connection.database, connection.accounts.clock().timestamp()
    card = model_setup_cards.find(database, params.card_id)
    if card is None or not model_setup_cards.settle(database, card.id, "not_now", now):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This model setup card no longer waits.")
    settled = model_setup_cards.find(database, card.id)
    assert settled is not None
    reply(connection.agent, connection.sessions, database, settled, now=now)
    return ModelSetupCardNotNowResult(card=view(settled))


async def save_key(
    connection: RpcConnection, params: ModelSetupCardSaveKeyParams
) -> ModelSetupCardSaveKeyResult:
    """Activate a compatible provider for a waiting Model setup card: either pasting and testing a
    new API key, or activating an already-saved key in one click when `key` is omitted."""
    database = connection.database
    now = connection.accounts.clock().timestamp()
    card = model_setup_cards.find(database, params.card_id)
    if card is None or card.state != "waiting":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This model setup card no longer waits.")

    typed_key = params.key.get_secret_value() if params.key is not None else None
    if typed_key is not None:
        try:
            checked_key = provider_keys.checked(typed_key)
        except provider_keys.KeyRefused as refused:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from None
    else:
        checked_key = None

    refused = await _activate(card.capability, params.provider, checked_key)
    if refused is None:
        carry_on_configured(
            connection.agent, connection.sessions, database, card.capability, now=now
        )
    updated = model_setup_cards.find(database, card.id)
    assert updated is not None
    return ModelSetupCardSaveKeyResult(card=view(updated), refused=refused)


async def _activate(
    capability: ModelCapability, provider_id: str, typed_key: str | None
) -> str | None:
    if capability == "image":
        return await _activate_image(provider_id, typed_key)
    if capability == "video":
        return await _activate_video(provider_id, typed_key)
    return await _activate_audio(provider_id, typed_key)


async def _activate_image(provider_id: str, typed_key: str | None) -> str | None:
    try:
        model = image_models.of_provider(cast(image_models.ProviderId, provider_id))
    except StopIteration:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Atlas doesn't know image provider {provider_id!r}."
        ) from None
    if typed_key is None:
        if provider_keys.value(model.key) is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Paste your {model.provider.name} key.")
        image_models.choose(model)
        return None
    check = await image_providers.check_key(model.provider, typed_key)
    if not check.works:
        return check.said or f"{model.provider.name} refused that key."
    provider_keys.save(model.key, typed_key)
    image_providers.heard_credit(model.provider, check.short)
    image_models.choose(model)
    return None


async def _activate_video(provider_id: str, typed_key: str | None) -> str | None:
    try:
        model = video_models.of_provider(cast(video_models.CloudVideoProviderId, provider_id))
    except StopIteration:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Atlas doesn't know video provider {provider_id!r}."
        ) from None
    assert model.key is not None
    if typed_key is None:
        if provider_keys.value(model.key) is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Paste your {model.provider.name} key.")
        video_models.choose(model)
        return None
    check = await video_providers.check_key(model.provider, typed_key)
    if not check.works:
        return check.said or f"{model.provider.name} refused that key."
    provider_keys.save(model.key, typed_key)
    video_models.choose(model)
    return None


async def _activate_audio(provider_id: str, typed_key: str | None) -> str | None:
    try:
        model = audio_models.of_provider(cast(audio_models.CloudAudioProviderId, provider_id))
    except StopIteration:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, f"Atlas doesn't know audio provider {provider_id!r}."
        ) from None
    assert model.key is not None
    if typed_key is None:
        if provider_keys.value(model.key) is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Paste your {model.provider.name} key.")
        audio_models.choose(model)
        return None
    check = await audio_providers.check_key(model.provider, typed_key)
    if not check.works:
        return check.said or f"{model.provider.name} refused that key."
    provider_keys.save(model.key, typed_key)
    audio_models.choose(model)
    return None


@dataclass(frozen=True)
class _ReplyTarget:
    agent: Agent
    sessions: LiveSessions
    database: sqlite3.Connection
    now: float


def carry_on_configured(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    capability: ModelCapability,
    *,
    now: float,
) -> None:
    """Settle every waiting Model setup card for `capability` once a model is active, and resume
    each waiting chat so Atlas carries out the user's original request."""
    label = _active_label(capability)
    if not label:
        return
    for card in model_setup_cards.waiting_for(database, capability):
        if model_setup_cards.settle(database, card.id, "configured", now, configured_label=label):
            settled = model_setup_cards.find(database, card.id)
            assert settled is not None
            reply(agent, sessions, database, settled, now=now)


def reply(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    card: model_setup_cards.ModelSetupCard,
    *,
    now: float,
) -> None:
    """The settled card is the user's reply in its chat: publish it and resume waiting work."""
    target = _ReplyTarget(agent, sessions, database, now)
    text = (
        model_setup_cards.carry_on_words(card.capability, card.configured_label)
        if card.state == "configured"
        else f"Not now: do what you can without an {card.name.lower()}."
    )
    session = sessions.open(card.session_id)
    session.publish(ModelSetupCardPayload(card=view(card)))
    if model_setup_cards.current_request(database, card) is None:
        return
    if session.running:
        try:
            session.correct(text)
        except CorrectionRefused:
            agent.one_offs.spawn("reply_after_run", _once_done(target, card, text))
        return
    _resume(target, card, text)


async def _once_done(
    target: _ReplyTarget,
    card: model_setup_cards.ModelSetupCard,
    text: str,
) -> None:
    session = target.sessions.open(card.session_id)
    await session.wait_run()
    if model_setup_cards.current_request(target.database, card) is None:
        return
    if session.running:
        with suppress(CorrectionRefused):
            session.correct(text)
        return
    _resume(target, card, text)


def _resume(
    target: _ReplyTarget,
    card: model_setup_cards.ModelSetupCard,
    text: str,
) -> None:
    session = target.sessions.open(card.session_id)
    waiting = model_setup_cards.current_request(target.database, card)
    resumed = None
    if waiting and waiting.status == "waiting" and waiting.wait_reason == "answer":
        with transaction(target.database):
            tasks.continue_task(target.database, waiting.id, now=target.now)
            resumed = tasks.claim(target.database, waiting.id, target.agent.owner, now=target.now)
    if resumed is None:
        return
    run = target.agent.run(
        card.session_id,
        text,
        trigger="chat",
        toolset="chat",
        resume_task=resumed,
        answer_text=text if resumed else None,
    )
    session.start_run(text, run)


MODEL_SETUP_CARD_ANSWERS = (
    rpc(
        "model_setup_card.list",
        list_cards,
        (
            "The chat's Model setup cards, oldest first, each under the reply whose step asked: "
            "waiting, configured or Not now."
        ),
    ),
    rpc(
        "model_setup_card.not_now",
        not_now,
        (
            "The user's Not now on a waiting Model setup card: settles the card and resumes the "
            "chat without that model. Refused (invalid params) for a card no longer waiting."
        ),
    ),
    rpc(
        "model_setup_card.save_key",
        save_key,
        (
            "Configure a waiting Model setup card's capability with a provider's API key (or omit "
            "key to activate an already-saved key in one click). Once configured, settles the card "
            "and carries the chat on automatically."
        ),
    ),
)
