"""`compose.submit`: a Compose press run in the user's Compose session, with what was in front;
`compose.app_act`: the words of a press over Atlas's own window read as a say phrase showing there
or a verb on its lit card."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.compose import (
    ComposeAppActParams,
    ComposeAppActResult,
    ComposeScreen,
    ComposeSubmitParams,
    ComposeSubmitResult,
)
from atlas.api.contracts.registry_compose import COMPOSE_APP_ACT, COMPOSE_SUBMIT
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.compose.blocklist import unseen_reason
from atlas.compose.compose import Screen
from atlas.harness.app_act_reading import Phrase, Shown
from atlas.pictures import Picture

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def submit(connection: RpcConnection, params: ComposeSubmitParams) -> ComposeSubmitResult:
    composer = connection.composer
    session_id = composer.session_for_press()
    session = connection.sessions.open(session_id) if session_id else connection.sessions.create()
    if session.running:
        message = "Atlas is still working on your last Compose press: stop it or wait for it."
        raise RpcError(RpcErrorCode.SESSION_BUSY, message)
    run = composer.press(session.id, params.instruction, screen(params.screen))
    connection.your_voice.refresh_if_due()
    connection.attach(session)
    session.start_run(params.instruction, run)
    return ComposeSubmitResult(
        status="streaming",
        session_id=session.id,
        message_id=run.message_id,
        epoch=session.epoch,
        latest_seq=session.latest_seq,
    )


async def app_act(connection: RpcConnection, params: ComposeAppActParams) -> ComposeAppActResult:
    shown = Shown(
        phrases=tuple(Phrase(one.id, one.words, one.sends) for one in params.phrases),
        card_lit=params.card_lit,
        question_waits=params.question_waits,
        confirm_waits=params.confirm_waits,
        yes_word=params.yes_word,
    )
    read = await connection.agent.read_app_act(params.words, shown)
    return ComposeAppActResult(
        verb=read.verb,
        phrase_ids=list(read.phrase_ids),
        words=read.words,
        amount=read.amount,
        currency=read.currency,
        book=read.book,
    )


def screen(shown: ComposeScreen) -> Screen:
    if reason := unseen_reason(shown.app, shown.url, shown.unseen):
        return Screen(app=shown.app, unseen=reason)
    image = shown.image
    return Screen(
        app=shown.app,
        title=shown.title,
        url=shown.url,
        selection=shown.selection,
        picture=Picture(image.media_type, image.data) if image else None,
    )


COMPOSE_ANSWERS = (
    answered_by(COMPOSE_SUBMIT, submit),
    answered_by(COMPOSE_APP_ACT, app_act),
)
