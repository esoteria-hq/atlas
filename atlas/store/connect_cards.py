"""Connect cards (GLOSSARY: Connect card): Atlas asking, in a chat, for a connector the request
needs or would do clearly better with. Each waits until the user connects that connector (any
account of it connected after it was asked, or for a card naming the account or workspace the
work needs, one that reaches it) or says Not now; either settles it once. A connection that misses
a card's target is noted, so the chat says which account it was, and the card goes on waiting."""

import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast
from urllib.parse import urlsplit

from atlas.store import checkpoints, connect_search, connections, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import CONNECT_CARDS, TASKS
from atlas.store.lifecycles import ConnectCardState as State


@dataclass(frozen=True)
class ConnectCard:
    id: str
    session_id: str
    tool_call_id: str
    connector: str
    why: str
    state: State
    asked_at: float
    # When it was connected or put off; None while it waits.
    settled_at: float | None = None
    # The account and workspace the work needs, when the app is connected to another; "" for any.
    target_account: str = ""
    target_workspace: str = ""
    # The newest connection made since it was asked that misses its target, once the chat said so.
    missed_connection: str | None = None
    task_id: str | None = None
    instruction_revision: str | None = None
    # The custom MCP server's address, for a card the user asked for by it (connector
    # `custom_mcp`); "" for any other card.
    server_url: str = ""
    # The name the user gave the custom connection the card is for on Connectors (its own, else
    # the first at its address); "" for none.
    server_name: str = ""
    # The lost custom connection the card asks to reconnect; None for any other card.
    connection_id: str | None = None

    @property
    def targeted(self) -> bool:
        return bool(self.target_account or self.target_workspace)

    @property
    def name(self) -> str:
        """How the card names what it asks for: the app, or a custom MCP server by the name the
        user gave it, else by its host."""
        if self.server_url:
            return self.server_name or urlsplit(self.server_url).hostname or self.server_url
        return connections.PROVIDER_NAMES.get(self.connector, self.connector)


_COLUMNS = (
    "id,session_id,tool_call_id,connector,why,state,asked_at,settled_at,"
    "target_account,target_workspace,missed_connection,task_id,instruction_revision,server_url,"
    "COALESCE((SELECT name FROM connections WHERE id=connect_cards.connection_id),"
    "(SELECT c.name FROM custom_mcp m JOIN connections c ON c.id=m.connection_id"
    " WHERE m.url=connect_cards.server_url ORDER BY m.rowid LIMIT 1),''),connection_id"
)


def ask(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    connector: str,
    why: str,
    now: float,
    account: str = "",
    workspace: str = "",
    task_id: str | None = None,
    instruction_revision: str | None = None,
    server_url: str = "",
    connection_id: str | None = None,
) -> ConnectCard:
    """The card a tool call asked for, for any account of `connector` or the `account` and
    `workspace` named, for a custom MCP server at `server_url`, or to reconnect the lost custom
    connection `connection_id` (at `server_url`); asking again in the same call keeps the first."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO connect_cards(id,session_id,tool_call_id,connector,why,"
            "asked_at,target_account,target_workspace,task_id,instruction_revision,server_url,"
            "connection_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                uuid.uuid4().hex,
                session_id,
                tool_call_id,
                connector,
                why,
                now,
                account.strip(),
                workspace.strip(),
                task_id,
                instruction_revision,
                server_url,
                connection_id,
            ),
        )
    found = of_call(database, session_id, tool_call_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, card_id: str) -> ConnectCard | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM connect_cards WHERE id=?", (card_id,)
    ).fetchone()
    return _card(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> ConnectCard | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM connect_cards WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    return _card(row) if row else None


def waiting_for(
    database: sqlite3.Connection,
    session_id: str,
    connector: str,
    *,
    account: str,
    workspace: str,
    server_url: str = "",
    since: float,
) -> ConnectCard | None:
    """The newest card in the session still waiting for `connector` (and the same account,
    workspace and server address), asked at `since` or later; None when none is."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM connect_cards WHERE session_id=? AND connector=? "
        "AND state='waiting' AND target_account=? AND target_workspace=? AND server_url=? "
        "AND asked_at>=? ORDER BY asked_at DESC, rowid DESC LIMIT 1",
        (session_id, connector, account.strip(), workspace.strip(), server_url, since),
    ).fetchone()
    return _card(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[ConnectCard]:
    """The session's Connect cards, oldest first."""
    return [
        _card(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM connect_cards WHERE session_id=? ORDER BY asked_at,rowid",
            (session_id,),
        )
    ]


def reaches(connection: connections.Connection, *, account: str, workspace: str) -> bool:
    """Whether `connection` is one the work can use: any account when neither is named, else that
    address (or name, for an app with none) and a workspace named in full, ignoring case, spaces
    and marks: its workspace's or CRM account's name or address, or the account's email domain
    ("esoteria.ai", "esoteria"), so an app with no workspace of its own (Google) can match too. A
    part of a name never matches: "labs" isn't "Esoteria Labs"."""
    if account and _key(account) not in {_key(connection.address), _key(connection.name)}:
        return False
    return not workspace or _key(workspace) in {_key(each) for each in _places(connection) if each}


def _places(connection: connections.Connection) -> list[str]:
    """The names a connection's workspace goes by: its workspace's or CRM account's name and
    address, the address's first part (acme.slack.com: acme), and the account's email domain."""
    place = connection.workspace or connection.crm
    names = [place.name, place.address] if place else []
    domain = connection.address.rpartition("@")[2] if "@" in connection.address else ""
    hosts = [each for each in (place.address if place else "", domain) if "." in each]
    return [*names, domain, *(each.split(".")[0] for each in hosts)]


def _key(text: str) -> str:
    return "".join(each for each in text.casefold() if each.isalnum())


def _reaches(
    database: sqlite3.Connection, card: ConnectCard, connection: connections.Connection
) -> bool:
    """Whether `connection` answers `card`: for a card asking to reconnect a custom connection, that
    connection alone; for a card asked by a server's address, a custom MCP connection at that
    address; else one reaching its account and workspace (`reaches`)."""
    if card.connection_id:
        return connection.id == card.connection_id
    if card.server_url:
        row = database.execute(
            "SELECT url FROM custom_mcp WHERE connection_id=?", (connection.id,)
        ).fetchone()
        return row is not None and row[0] == card.server_url
    return reaches(connection, account=card.target_account, workspace=card.target_workspace)


def connected_as(database: sqlite3.Connection, card: ConnectCard) -> tuple[str, str]:
    """The account and its workspace (or CRM account) that answered a connected card: the newest
    of its connector's connections made between asking and settling that reach it, even one since
    disconnected, never a later one; empty for any other card."""
    if card.state != "connected" or card.settled_at is None:
        return "", ""
    settled_at = card.settled_at
    return _named(
        _newest(
            each
            for each in _made_since(database, card.connector, card.asked_at)
            if each.connected_at <= settled_at and _reaches(database, card, each)
        )
    )


def missed(database: sqlite3.Connection) -> list[tuple[ConnectCard, connections.Connection]]:
    """The waiting cards with a target whose newest connection made since they were asked misses
    it, and that connection, once each: none the chat was already told of (`note_missed`), and
    none an earlier connection already answered."""
    found: list[tuple[ConnectCard, connections.Connection]] = []
    answered_ids = {card.id for card in answered(database)}
    for card in _waiting(database):
        newest = _newest(_made_since(database, card.connector, card.asked_at))
        if (
            card.targeted
            and card.id not in answered_ids
            and newest is not None
            and newest.state == "connected"
            and not _reaches(database, card, newest)
            and newest.id != card.missed_connection
        ):
            found.append((card, newest))
    return found


def note_missed(database: sqlite3.Connection, card_id: str, connection_id: str) -> None:
    """The chat was told this connection misses the card's target."""
    with transaction(database):
        database.execute(
            "UPDATE connect_cards SET missed_connection=? WHERE id=?", (connection_id, card_id)
        )


def missed_as(database: sqlite3.Connection, card: ConnectCard) -> tuple[str, str]:
    """The account and workspace of the connection a waiting card was answered with that missed
    its target; empty for any other card."""
    if card.state != "waiting" or card.missed_connection is None:
        return "", ""
    return _named(connections.find_connection(database, card.missed_connection))


def _named(connection: connections.Connection | None) -> tuple[str, str]:
    if connection is None:
        return "", ""
    place = connection.workspace or connection.crm
    return connection.address or connection.name, place.name if place else ""


def _newest(each: Iterable[connections.Connection]) -> connections.Connection | None:
    return max(each, key=lambda one: one.connected_at, default=None)


def _made_since(
    database: sqlite3.Connection, connector: str, since: float
) -> list[connections.Connection]:
    return [
        each
        for each in connections.list_connections(database)
        if each.provider == connector and each.connected_at >= since
    ]


def connected_since(database: sqlite3.Connection, connector: str, since: float) -> bool:
    """True when an account of `connector` the user connected at or after `since` is connected."""
    return any(each.state == "connected" for each in _made_since(database, connector, since))


def connected_apps(database: sqlite3.Connection, connector: str, since: float) -> str:
    """`connector`'s app as the user knows it once they connected it: a custom connection by the
    names of those connected at or after `since`, else of every one connected
    (`connections.apps_named`)."""
    made = [each for each in _made_since(database, connector, since) if each.state == "connected"]
    every = [each for each in connections.list_connections(database) if each.state == "connected"]
    return connections.apps_named(connector, made or every)


def carry_on_words(name: str, account: str = "") -> str:
    """The user's word, in the chat or work that waited for the app they call `name`, that it is
    connected, as `account` when the work needed a particular one."""
    return (
        f"I connected {name} as {account}: carry on."
        if account
        else (f"I connected {name}: carry on.")
    )


def answered(database: sqlite3.Connection) -> list[ConnectCard]:
    """The waiting cards whose connector the user has connected since each was asked, with an
    account that reaches the card's target when it names one."""
    return [
        card
        for card in _waiting(database)
        if any(
            each.state == "connected" and _reaches(database, card, each)
            for each in _made_since(database, card.connector, card.asked_at)
        )
    ]


def _waiting(database: sqlite3.Connection) -> list[ConnectCard]:
    return [
        _card(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM connect_cards WHERE state='waiting' ORDER BY asked_at"
        )
    ]


def settle(database: sqlite3.Connection, card_id: str, state: State, now: float) -> bool:
    """Connected or Not now, once: False when the card no longer waits."""
    with transaction(database):
        return CONNECT_CARDS.move(
            database, card_id, state, sources=("waiting",), sets={"settled_at": now}
        )


def _card(row: tuple[object, ...]) -> ConnectCard:
    (
        identifier,
        session,
        call,
        connector,
        why,
        state,
        asked_at,
        settled_at,
        account,
        workspace,
        missed_connection,
        task_id,
        instruction_revision,
        server_url,
        server_name,
        connection_id,
    ) = row
    return ConnectCard(
        str(identifier),
        str(session),
        str(call),
        str(connector),
        str(why),
        cast(State, state),
        float(cast(float, asked_at)),
        None if settled_at is None else float(cast(float, settled_at)),
        str(account),
        str(workspace),
        None if missed_connection is None else str(missed_connection),
        None if task_id is None else str(task_id),
        None if instruction_revision is None else str(instruction_revision),
        str(server_url),
        str(server_name),
        None if connection_id is None else str(connection_id),
    )


def current_request(database: sqlite3.Connection, card: ConnectCard) -> tasks.Task | None:
    """Only the original task and unchanged direction can consume this connector response.
    Unbound cards from an older release settle without resuming any work.
    """
    if not card.task_id or not card.instruction_revision:
        return None
    task = tasks.find(database, card.task_id)
    current = tasks.current(database, card.session_id)
    if (
        task is None
        or current is None
        or current.id != task.id
        or task.stop_requested
        or task.superseded
        or task.status not in TASKS.group("unfinished")
        or checkpoints.revision(database, task) != card.instruction_revision
    ):
        return None
    latest = database.execute(
        f"SELECT call_id FROM task_steps WHERE task_id=? AND {connect_search.ASKS_THE_USER} "
        "ORDER BY rowid DESC LIMIT 1",
        (task.id,),
    ).fetchone()
    return task if latest and latest[0] == card.tool_call_id else None
