"""Connect cards over the socket: `connect_card.list`,
`connect_card.not_now` and `connect_card.save_key`, the `connect.card` event, and the user's reply
each one is."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import suppress
from typing import TYPE_CHECKING

from atlas.api import screen_control, take_over_connect
from atlas.api.connection_keys import add_key
from atlas.api.connectors import find_connector
from atlas.api.contracts.connect_cards import (
    CompanionOffer,
    ConnectCard,
    ConnectCardListParams,
    ConnectCardListResult,
    ConnectCardNotNowParams,
    ConnectCardNotNowResult,
    ConnectCardPayload,
    ConnectCardSaveKeyParams,
    ConnectCardSaveKeyResult,
)
from atlas.api.contracts.connections import ConnectionAddKeyParams
from atlas.api.contracts.connectors import KeyHelp
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.live_sessions import CorrectionRefused, LiveSessions
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.harness.agent import Agent
from atlas.integrations.providers import Providers
from atlas.store import connect_cards, tasks
from atlas.store.db import transaction
from atlas.tools import connectable_apps

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def view(
    database: sqlite3.Connection,
    card: connect_cards.ConnectCard,
    providers: Providers | None = None,
) -> ConnectCard:
    account, workspace = connect_cards.connected_as(database, card)
    missed_account, missed_workspace = connect_cards.missed_as(database, card)
    companions = (
        [
            CompanionOffer(id=cid, name=cname, about=cabout)
            for cid, cname, cabout in connectable_apps.companions_for(
                database, card.connector, providers
            )
        ]
        if card.state == "connected"
        else []
    )
    return ConnectCard(
        id=card.id,
        session_id=card.session_id,
        tool_call_id=card.tool_call_id,
        connector=card.connector,
        name=card.name,
        why=card.why,
        state=card.state,
        asked_at=card.asked_at,
        category="answer",
        category_reason="",
        connected_account=account,
        connected_workspace=workspace,
        target_account=card.target_account,
        target_workspace=card.target_workspace,
        missed_account=missed_account,
        missed_workspace=missed_workspace,
        key_help=key_help(card.connector, providers),
        server_url=card.server_url,
        connection_id=card.connection_id,
        reconnect=card.reconnect,
        companions=companions,
    )


def key_help(
    connector: str,
    providers: Providers | None = None,
    *,
    for_save: bool = False,
) -> KeyHelp | None:
    """Where to find the key of an app the card can connect with only its key: one that connects
    by a key (or by sign-in or key when no sign-in client is set up, or when saving a fallback key)
    and asks nothing beside it that has no default. Null for any other."""
    found = find_connector(connector)
    if found is None or found.key_help is None:
        return None
    if any(
        setting.secret or (setting.asked == "with_key" and setting.default is None)
        for setting in found.settings
    ):
        return None
    if found.connects_by == "key":
        return found.key_help
    if found.connects_by == "sign_in_or_key" and (
        for_save or (providers is not None and not providers.signs_in(connector))
    ):
        return found.key_help
    return None


def asked_by(
    database: sqlite3.Connection, providers: Providers | None = None
) -> Callable[[str, str], ConnectCard | None]:
    """The Connect card a tool call asked for, by session and call id, as live runs publish it."""

    def asked(session_id: str, call_id: str) -> ConnectCard | None:
        card = connect_cards.of_call(database, session_id, call_id)
        return view(database, card, providers) if card else None

    return asked


async def list_cards(
    connection: RpcConnection, params: ConnectCardListParams
) -> ConnectCardListResult:
    providers = connection.accounts.providers
    return ConnectCardListResult(
        cards=[
            view(connection.database, card, providers)
            for card in connect_cards.of_session_and_routines(
                connection.database, params.session_id
            )
        ]
    )


async def not_now(
    connection: RpcConnection, params: ConnectCardNotNowParams
) -> ConnectCardNotNowResult:
    database, providers = connection.database, connection.accounts.providers
    now = connection.accounts.clock().timestamp()
    card = connect_cards.find(database, params.card_id)
    if card is None or not connect_cards.settle(database, card.id, "not_now", now):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This Connect card no longer waits.")
    settled = connect_cards.find(database, card.id)
    assert settled is not None
    reply(connection.agent, connection.sessions, database, settled, now=now)
    return ConnectCardNotNowResult(card=view(database, settled, providers))


async def save_key(
    connection: RpcConnection, params: ConnectCardSaveKeyParams
) -> ConnectCardSaveKeyResult:
    """The card's Save: its app connected with the key exactly as the Connectors page connects it
    (`connection.add_key`, the settings beside the key taking their defaults and those asked once
    it is good left for the Connectors page), then the card settled and its chat carried on as
    the recovery loop does; the app's refusal leaves it waiting."""
    database, accounts = connection.database, connection.accounts
    card = connect_cards.find(database, params.card_id)
    if card is None or card.state != "waiting":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This Connect card no longer waits.")
    if key_help(card.connector, accounts.providers, for_save=True) is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"{card.name} connects on the Connectors page.")
    now = accounts.clock().timestamp()
    added = await add_key(
        database,
        accounts.providers,
        ConnectionAddKeyParams.model_validate(
            {"connector": card.connector, "key": params.key, "settings": {}}
        ),
        now=now,
    )
    if added.connection is not None:
        carry_on_connected(connection.agent, connection.sessions, database, now)
        take_over_connect.close_take_overs_for_provider(
            screen_control.HandBackUsing(database, accounts.desk, connection.agent),
            card.connector,
            now=now,
        )
    saved = connect_cards.find(database, card.id)
    assert saved is not None
    return ConnectCardSaveKeyResult(
        card=view(database, saved, accounts.providers), refused=added.refused
    )


def _shown(
    sessions: LiveSessions, database: sqlite3.Connection, card: connect_cards.ConnectCard
) -> ConnectCard:
    read = getattr(sessions, "connect_card", None)
    found = read(card.session_id, card.tool_call_id) if callable(read) else None
    return found if isinstance(found, ConnectCard) else view(database, card)


def carry_on_connected(
    agent: Agent, sessions: LiveSessions, database: sqlite3.Connection, now: float
) -> None:
    """Each waiting card whose connector the user has connected since (an account that reaches its
    target, when it names one) is settled, and its chat carries on with their word that they
    connected it. A card whose target the newest connection misses is published once more, naming
    that account, and goes on waiting: the work never carries on as if it were fixed."""
    for card, connection in connect_cards.missed(database):
        connect_cards.note_missed(database, card.id, connection.id)
        noted = connect_cards.find(database, card.id)
        assert noted is not None
        sessions.open(card.session_id).publish(
            ConnectCardPayload(card=_shown(sessions, database, noted))
        )
    for card in connect_cards.answered(database):
        if connect_cards.settle(database, card.id, "connected", now):
            settled = connect_cards.find(database, card.id)
            assert settled is not None
            reply(agent, sessions, database, settled, now=now)


def reply(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    card: connect_cards.ConnectCard,
    *,
    now: float,
) -> None:
    """The settled card is the user's next message in its chat: it is published, and the work
    waiting on it resumes with that answer (a run going on hears it as their correction)."""
    text = (
        connect_cards.carry_on_words(
            card.name, connect_cards.connected_as(database, card)[0] if card.targeted else ""
        )
        if card.state == "connected"
        else f"Not now: do what you can without {card.name}."
    )
    session = sessions.open(card.session_id)
    session.publish(ConnectCardPayload(card=_shown(sessions, database, card)))
    if connect_cards.current_request(database, card) is None:
        return
    if session.running:
        try:
            session.correct(text)
        except CorrectionRefused:
            agent.one_offs.spawn(
                "reply_after_run", _once_done(agent, sessions, database, card, text, now)
            )
        return
    _resume(agent, sessions, database, card, text, now)


async def _once_done(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    card: connect_cards.ConnectCard,
    text: str,
    now: float,
) -> None:
    session = sessions.open(card.session_id)
    await session.wait_run()
    if connect_cards.current_request(database, card) is None:
        return
    if session.running:
        with suppress(CorrectionRefused):
            session.correct(text)
        return
    _resume(agent, sessions, database, card, text, now)


def _resume(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    card: connect_cards.ConnectCard,
    text: str,
    now: float,
) -> None:
    session = sessions.open(card.session_id)
    waiting = connect_cards.current_request(database, card)
    resumed = None
    if waiting and waiting.status == "waiting" and waiting.wait_reason == "answer":
        with transaction(database):
            tasks.continue_task(database, waiting.id, now=now)
            resumed = tasks.claim(database, waiting.id, agent.owner, now=now)
    if resumed is None:
        return
    run = agent.run(
        card.session_id,
        text,
        trigger="chat",
        toolset="chat",
        resume_task=resumed,
        answer_text=text if resumed else None,
    )
    session.start_run(text, run)


CONNECT_CARD_ANSWERS = (
    rpc(
        "connect_card.list",
        list_cards,
        (
            "The chat's Connect cards, oldest first, each under the reply whose AskToConnect"
            " step asked: waiting, connected or Not now."
        ),
    ),
    rpc(
        "connect_card.not_now",
        not_now,
        (
            "The user's Not now on a waiting Connect card: their reply, so Atlas carries the"
            " chat on doing what it can without that connector. Connecting it (any account of"
            " it, connected after Atlas asked) is the other reply, which the engine notices by"
            " itself. Refused (invalid params) for a card no longer waiting."
        ),
    ),
    rpc(
        "connect_card.save_key",
        save_key,
        (
            "Save on a waiting Connect card that asks for its app's key (`key_help`): the key"
            " is tested and kept exactly as `connection.add_key` does, and once it connects the"
            ' card settles and the chat carries on ("I connected Instantly: carry on."), the'
            " model never seeing the key. A key the app refuses is answered with its words and"
            " the card waits on. Refused (invalid params) for a card no longer waiting or one"
            " that doesn't ask for a key."
        ),
    ),
)
