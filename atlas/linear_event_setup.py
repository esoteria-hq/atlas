"""Admin setup binds a protected signing secret to the user's accepted routine revision."""

import argparse
import sqlite3
import sys
from getpass import getpass
from typing import Protocol

from atlas.integrations.linear_events import Binding, save
from atlas.store import connections, db, routines


def configure(database: sqlite3.Connection, route: str, binding: Binding) -> None:
    account = connections.find_connection(database, binding.connection_id)
    routine = routines.find(database, binding.routine_id)
    if account is None or account.provider != "linear" or account.workspace is None:
        raise ValueError("Select an existing Linear organization connection in this profile.")
    if binding.ambient:
        save(route, binding)
        return
    if routine is None or routine.deleted or routine.revision != binding.revision:
        raise ValueError("Select the current accepted routine revision.")
    if not routines.watches_linear_team(
        routine, binding.connection_id, binding.team_id, binding.actions
    ):
        raise ValueError(
            "First save a routine that starts on this team's Linear issues: " + binding.source
        )
    save(route, binding)


class CommandParsers(Protocol):
    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser: ...


def add_command(commands: CommandParsers) -> None:
    events = commands.add_parser(
        "linear-event", help="configure a profile's protected Linear event binding"
    )
    events.add_argument("--route", required=True)
    events.add_argument("--connection", required=True)
    events.add_argument("--routine", default="")
    events.add_argument("--ambient", action="store_true")
    events.add_argument("--revision", type=int, default=1)
    events.add_argument("--team", required=True)
    events.add_argument("--actions", default="update")
    events.add_argument("--project")
    events.add_argument("--issue")


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    secret = (
        getpass("Linear webhook signing secret: ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    connection = db.connect()
    try:
        configure(
            connection,
            args.route,
            Binding(
                args.connection,
                args.routine,
                args.revision,
                args.team,
                tuple(sorted(set(args.actions.split(",")))),
                secret,
                args.project,
                args.issue,
                args.ambient,
            ),
        )
        print("Configured /events/linear/" + args.route + ". Register this route at the gateway.")
    except ValueError as error:
        parser.exit(2, f"atlas linear-event: {error}\n")
    finally:
        connection.close()
