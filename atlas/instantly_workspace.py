"""`atlas instantly-workspace set`: the operator gives this Profile its Atlas-supplied Instantly
connection, the rep's own workspace in Esoteria's Instantly account, which the operator makes
there by hand, its key on stdin (`profilectl instantly-workspace <name>` runs it as the Profile's
user). The key is tested with one read of the workspace, as a key the rep pastes is, then kept as
any connection's key, the connection marked Atlas-supplied (`store.connections.atlas_supplied`):
never one of the rep's connections, never theirs to disconnect, and apart from any Instantly the
rep connected, so the Instantly campaign code reaches it unchanged. Setting it again replaces it: a
new key for the same workspace at any time, another workspace only once every Atlas mailbox
bought in this one has ended and no order there is unsettled (`WorkspaceInUse` otherwise), since
Atlas reaches only the workspace it holds and would never end them there. Atlas mailboxes are
offered only while it exists (`approvals.mailbox_quotes.available`)."""

import argparse
import asyncio
import sqlite3
import sys
import time
from datetime import UTC, datetime
from getpass import getpass

import httpx

from atlas.integrations import instantly
from atlas.integrations.keys import KeyRefused
from atlas.integrations.tokens import delete_tokens, save_key
from atlas.linear_event_setup import CommandParsers
from atlas.store import atlas_mailboxes, db
from atlas.store.connections import Connection, atlas_supplied, delete_connection, save_connection
from atlas.store.db import transaction


class WorkspaceInUse(Exception):
    """Another workspace can't replace this one yet: Atlas mailboxes bought in it haven't ended,
    or an order there isn't settled. The message says so, for the operator."""


async def save_workspace(
    database: sqlite3.Connection, key: str, *, http: httpx.AsyncClient, now: float
) -> Connection:
    """The Profile's Atlas-supplied Instantly connection to the workspace `key` is for, in place
    of any it had. Raises KeyRefused for a key Instantly refuses, and WorkspaceInUse for another
    workspace while this one still holds Atlas mailboxes, storing nothing."""
    if not key:
        raise KeyRefused("The workspace's key is empty.")
    account = await instantly.check_key(http, key)
    with transaction(database):
        before = atlas_supplied(database, "instantly")
        if before is not None and before.account_key != f"atlas:{account.key}":
            _never_with_mailboxes(database, before)
        connection = save_connection(
            database,
            provider="instantly",
            address="",
            name=account.name,
            scopes=(),
            now=now,
            # Its own key, so a workspace the rep also connected stays two connections.
            key=f"atlas:{account.key}",
            atlas_supplied=True,
        )
        if before is not None and before.id != connection.id:
            delete_connection(database, before.id)
    save_key(connection.id, key)
    if before is not None and before.id != connection.id:
        delete_tokens(before.id)
    return connection


def _never_with_mailboxes(database: sqlite3.Connection, workspace: Connection) -> None:
    """Raises WorkspaceInUse while the workspace still holds Atlas mailboxes or an order."""
    held, in_flight = atlas_mailboxes.not_ended_in(database, workspace.id)
    if not held and not in_flight:
        return
    holding = (
        f"{len(held):,} Atlas mailboxes that haven't ended (the last on"
        f" {_day(max(mailbox.ends_at for mailbox in held))})"
        if held
        else f"{in_flight:,} Atlas mailbox orders still being settled"
    )
    raise WorkspaceInUse(
        f"The workspace {workspace.name} holds {holding}, which Atlas would no longer reach to"
        " end. Give a new key for that workspace instead, or set another once they have ended."
    )


def _day(at: float) -> str:
    moment = datetime.fromtimestamp(at, UTC)
    return f"{moment:%B} {moment.day}, {moment.year}"


def add_command(commands: CommandParsers) -> None:
    workspace = commands.add_parser(
        "instantly-workspace", help="this Profile's Atlas-supplied Instantly workspace"
    )
    workspace.add_subparsers(dest="action", required=True).add_parser(
        "set", help="its key on stdin (profilectl, as the profile's user)"
    )


def run_command(parser: argparse.ArgumentParser) -> None:
    key = (
        getpass("The workspace's Instantly API key: ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    database = db.connect()
    try:
        connection = asyncio.run(_saved(database, key))
    except (KeyRefused, WorkspaceInUse) as refused:
        parser.exit(2, f"atlas instantly-workspace set: {refused}\n")
    finally:
        database.close()
    print(f"Atlas mailboxes now buy into the Instantly workspace {connection.name}.")


async def _saved(database: sqlite3.Connection, key: str) -> Connection:
    async with httpx.AsyncClient(timeout=30) as http:
        return await save_workspace(database, key, http=http, now=time.time())  # noqa: TID251 - written before the clock rule
