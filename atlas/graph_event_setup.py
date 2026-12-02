"""Microsoft admin CLI installs protected subscriptions or checks for exact selected resources."""

import argparse
import asyncio
import secrets

from atlas.connections.graph_event_setup import configure
from atlas.connections.reach import Using, reach_by_id
from atlas.harness.agent import Clock
from atlas.integrations.errors import ProviderError
from atlas.integrations.graph_event_bindings import Binding, GraphProduct
from atlas.integrations.providers import providers_from_config
from atlas.linear_event_setup import CommandParsers
from atlas.store import db


def add_command(commands: CommandParsers) -> None:
    events = commands.add_parser(
        "graph-event", help="install a selected Microsoft resource observer"
    )
    events.add_argument("--route", required=True)
    events.add_argument("--connection", required=True)
    events.add_argument(
        "--product", choices=("mail", "calendar", "drive", "teams", "transcripts"), required=True
    )
    events.add_argument("--resource", required=True)
    events.add_argument("--callback", required=True)
    events.add_argument("--tenant", default="")
    events.add_argument("--revision", type=int, default=1)
    events.add_argument("--checks-only", action="store_true")


async def setup(
    using: Using,
    route: str,
    connection_id: str,
    product: GraphProduct,
    resource: str,
    callback: str,
    tenant: str,
    revision: int,
    checks_only: bool = False,
) -> None:
    reach = reach_by_id(using, connection_id)
    if reach is None:
        raise ValueError("Select this Profile's current Microsoft account.")
    binding = Binding(
        connection_id,
        resource,
        product,
        secrets.token_urlsafe(32),
        "",
        revision,
        callback,
        0,
        tenant,
    )
    await configure(reach, route, binding, push=not checks_only)


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser, clock: Clock) -> None:
    database, providers = db.connect(), providers_from_config()
    try:
        asyncio.run(
            setup(
                Using(database, providers, clock),
                args.route,
                args.connection,
                args.product,
                args.resource,
                args.callback,
                args.tenant,
                args.revision,
                args.checks_only,
            )
        )
        print("Configured the selected resource. Other Microsoft resources are not covered.")
    except (ValueError, ProviderError) as error:
        parser.exit(2, f"atlas graph-event: {error}\n")
    finally:
        database.close()
