"""Admin setup verifies workspace and channel visibility before binding signed Slack delivery."""

import argparse
import asyncio
import sys
from getpass import getpass

from atlas.connections.reach import Using, reach_by_id
from atlas.harness.agent import Clock
from atlas.integrations.providers import providers_from_config
from atlas.integrations.slack_events import Binding, binding_key, load, save, validate
from atlas.linear_event_setup import CommandParsers
from atlas.store import db


async def configure(using: Using, route: str, binding: Binding) -> None:
    validate(binding)
    reach = reach_by_id(using, binding.connection_id)
    if reach is None or reach.connection.provider != "slack" or reach.connection.workspace is None:
        raise ValueError("Select this Profile's connected Slack workspace.")
    if reach.connection.workspace.id != binding.workspace_id:
        raise ValueError("The signing binding must use this account's exact workspace.")
    previous = load(binding_key(route, binding.connection_id))
    if previous and previous != binding and binding.revision <= previous.revision:
        raise ValueError("Increase the revision when changing a protected binding.")
    for channel in binding.channel_ids:
        await reach.slack().channel(reach, channel)
    save(route, binding)


def add_command(commands: CommandParsers) -> None:
    events = commands.add_parser(
        "slack-event", help="configure this Profile's signed Slack channels"
    )
    events.add_argument("--route", required=True)
    events.add_argument("--connection", required=True)
    events.add_argument("--workspace", required=True)
    events.add_argument("--channels", required=True)
    events.add_argument("--revision", type=int, default=1)


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser, clock: Clock) -> None:
    secret = (
        getpass("Slack app signing secret: ")
        if sys.stdin.isatty()
        else sys.stdin.readline().strip()
    )
    database, providers = db.connect(), providers_from_config()
    try:
        binding = Binding(
            args.connection,
            args.workspace,
            tuple(sorted(set(args.channels.split(",")))),
            args.revision,
            secret,
        )
        asyncio.run(configure(Using(database, providers, clock), args.route, binding))
        print("Configured /events/slack/" + args.route + ". Register the app-wide gateway route.")
    except ValueError as error:
        parser.exit(2, f"atlas slack-event: {error}\n")
    finally:
        database.close()
