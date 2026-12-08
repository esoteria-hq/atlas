"""`atlas relay`: run the standalone HTTPS-to-WebSocket webhook relay server."""

from __future__ import annotations

import argparse
import os
from typing import TYPE_CHECKING

import uvicorn

from atlas.gateway.relay import RelayConfig, create_app, parse_tokens

if TYPE_CHECKING:
    from atlas.linear_event_setup import CommandParsers


def add_command(commands: CommandParsers) -> None:
    parser = commands.add_parser(
        "relay",
        help="Run the standalone webhook relay server for self-hosted Atlas engines",
    )
    parser.add_argument("--host", default=os.environ.get("ATLAS_RELAY_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ATLAS_RELAY_PORT", "8795")))
    parser.add_argument(
        "--public-url",
        default=os.environ.get("ATLAS_RELAY_PUBLIC_URL", ""),
        help="Public HTTPS origin terminating TLS in front of this relay (https://...)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("ATLAS_RELAY_TOKEN"),
        help="Single tenant bearer token (for a personal VPS relay)",
    )
    parser.add_argument(
        "--tokens",
        default=os.environ.get("ATLAS_RELAY_TOKENS"),
        help='Multi-tenant tokens as JSON {"token": "tenant"} or comma-separated tenant:token',
    )
    parser.add_argument("--gmail-topic", default=os.environ.get("ATLAS_GMAIL_PUBSUB_TOPIC"))
    parser.add_argument(
        "--gmail-service-account",
        default=os.environ.get("ATLAS_GMAIL_PUBSUB_SERVICE_ACCOUNT"),
    )
    parser.add_argument("--gmail-door", default=os.environ.get("ATLAS_GMAIL_ROUTE"))
    parser.add_argument("--slack-door", default=os.environ.get("ATLAS_SLACK_ROUTE"))


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    try:
        tokens = parse_tokens(single=args.token, raw_map=args.tokens)
        cfg = RelayConfig(
            public_url=args.public_url,
            tokens=tokens,
            gmail_topic=args.gmail_topic or None,
            gmail_service_account=args.gmail_service_account or None,
            gmail_door=args.gmail_door or None,
            slack_door=args.slack_door or None,
        )
    except ValueError as error:
        parser.exit(2, f"atlas relay: {error}\n")
    uvicorn.run(create_app(cfg), host=args.host, port=args.port)
