"""`compose.submit`: a Compose press run in the user's Compose session, with what was in front;
`compose.app_act`: the words of a press over Atlas's own window read as a say phrase showing there
or a verb on its lit card."""

from __future__ import annotations

import json
import sqlite3
from functools import partial
from typing import TYPE_CHECKING

from atlas.api.contracts.compose import (
    ComposeAppActParams,
    ComposeAppActResult,
    ComposeReleaseParams,
    ComposeReleaseResult,
    ComposeScreen,
    ComposeSubmitParams,
    ComposeSubmitResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.compose.blocklist import BLOCKED_APPS, unseen_reason
from atlas.compose.compose import Screen, prepare_screen
from atlas.devices.devices import PRESS_REPLACED, PRESS_WITHDRAWN, PressWindow
from atlas.harness.app_act_reading import Phrase, Shown
from atlas.pictures import Picture
from atlas.store import action_reviews, tasks
from atlas.store.db import transaction
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER

if TYPE_CHECKING:
    from atlas.api.approval_cards import ApprovalDesk
    from atlas.api.ws import RpcConnection


def _apps_lost(
    db: sqlite3.Connection, desk: ApprovalDesk, task_id: str, now: float, why: str
) -> None:
    """Withdraw what a press left waiting once nobody can approve it: an app or screen
    permission, or its next named click."""
    cards = db.execute(
        "SELECT a.id,a.kind,a.payload FROM approvals a JOIN action_reviews r ON r.card_id=a.id "
        "JOIN tasks t ON t.id=r.task_id WHERE t.id=? AND t.trigger='compose' "
        "AND a.status='pending' AND a.kind IN "
        "('mac_app.use','screen_control.lease','auto_review.action')",
        (task_id,),
    ).fetchall()
    ours = [
        card_id
        for card_id, kind, payload in cards
        if kind != "auto_review.action"
        or json.loads(payload).get("tool") in DRIVES_THE_USERS_COMPUTER
    ]
    if not ours:
        return
    with transaction(db):
        # What else the press drafted, an email say, waits on as it does after Stop. Stopping the
        # request revokes the rest, Bring back and a late Always allow too.
        action_reviews.keep_own_cards(db, task_id, but=ours)
        tasks.stop(db, task_id, now=now, cancel_routines=False)
        for card_id in ours:
            desk.dismiss(card_id, by=None, problem=why)


async def release(connection: RpcConnection, params: ComposeReleaseParams) -> ComposeReleaseResult:
    """The Mac locks, sleeps or signs out: what this press asked can't be allowed from elsewhere."""
    press, connection.voice_app_press = connection.voice_app_press, None
    if press:
        connection.devices.release_press(press[2], PRESS_WITHDRAWN)
    return ComposeReleaseResult(released=press is not None)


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
    origin = params.device_id if connection.client == "desktop" and ready_screen.picture else None
    front = params.front_window
    identity = None
    if origin and front and ready_screen.app and not ready_screen.selection:
        identity = (
            front.pid,
            front.window_id,
            front.bundle_id,
            ready_screen.app,
            ready_screen.title or "",
        )
    target = PressWindow(
        identity, partial(_apps_lost, connection.database, connection.accounts.desk)
    )

    def bind(task_id: str) -> None:
        # Called only for admitted work. A question's answer can keep the same task.
        previous = connection.voice_app_press
        connection.devices.bind_press(
            task_id,
            device_id=origin,
            signed_in_as=connection.desktop,
            blocked_apps=BLOCKED_APPS,
            window=target,
        )
        device = connection.devices.compose_device(task_id)
        if previous and previous[0] != task_id and params.device_id in (None, previous[1]):
            # A window that couldn't be read names no desktop, but it is still this one's new press.
            connection.devices.release_press(previous[2], PRESS_REPLACED)
        connection.voice_app_press = (task_id, device.device_id, target) if device else None

    run = composer.press(
        session.id,
        params.instruction,
        ready_screen,
        picture_prepared=True,
        bind_press=bind,
    )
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
        "compose.release",
        release,
        "The Mac locks, sleeps or signs out: the last press's computer permissions are withdrawn.",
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
