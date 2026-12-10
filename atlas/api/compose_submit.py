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
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.compose.blocklist import unseen_reason
from atlas.compose.compose import Screen, prepare_screen
from atlas.harness.app_act_reading import Phrase, Shown
from atlas.pictures import Picture

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def submit(connection: RpcConnection, params: ComposeSubmitParams) -> ComposeSubmitResult:
    composer = connection.composer
    existing = composer.session_for_press()
    if existing and (live := connection.sessions.get(existing)) is not None and live.running:
        message = "Atlas is still working on your last Compose press: stop it or wait for it."
        raise RpcError(RpcErrorCode.SESSION_BUSY, message)
    ready_screen = await prepare_screen(screen(params.screen))
    session_id = composer.session_for_press()
    session = connection.sessions.open(session_id) if session_id else connection.sessions.create()
    if session.running:
        message = "Atlas is still working on your last Compose press: stop it or wait for it."
        raise RpcError(RpcErrorCode.SESSION_BUSY, message)
    run = composer.press(session.id, params.instruction, ready_screen, picture_prepared=True)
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
    rpc(
        "compose.submit",
        submit,
        (
            "A Compose press: the user's words and what was in front. It runs in the user's"
            " Compose session (the latest one active in the last 3 hours, else a new one),"
            " never listed or opened from chat; this client is attached and the run's events"
            " follow the answer. Refused with SESSION_BUSY while that session's run is still"
            " going."
        ),
    ),
    rpc(
        "compose.app_act",
        app_act,
        (
            "The user's words over Atlas's own window read as what they ask there: phrase"
            " (`phrase_ids`, from the say phrases sent: one to run, two or more that fit about"
            " equally for the user to choose between), a verb on its lit card (approve,"
            " dismiss, revise with `words` the change, next, value with `usd` and `book`; none"
            " when no card is lit, except a card's plain words, which stay their verb), or none"
            " when they ask something else, so the desktop runs them as an ordinary"
            " compose.submit. A card's plain words with a card lit are read without the model;"
            " a reading that fails is none. A phrase that sends is chosen alone only from its"
            " own words or a plain send word. Nothing is decided here: the app runs the phrase,"
            " or carries the verb out on its card with `approval.decide` `by: spoken`."
        ),
    ),
)
