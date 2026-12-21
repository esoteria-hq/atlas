"""CLI subcommand `atlas node`: headless coding worker daemon for Atlas Code."""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import os
import signal
import socket
import sys
import uuid
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import urlsplit

from atlas import paths
from atlas.node.worker import NodeConfig, run_node

_CONNECT_CODE_PREFIX = "atlas1_"
_NODE_ID_FILENAME = "node-id"


class _CommandParsers(Protocol):
    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser: ...


def add_command(commands: _CommandParsers) -> None:
    """Register `atlas node` on the CLI subparser table."""
    node = commands.add_parser(
        "node",
        help="run a headless Atlas Code worker connecting outbound to an Atlas engine",
    )
    node.add_argument(
        "--connect-code",
        help="Atlas connect code (`atlas1_...`; fallback: ATLAS_NODE_CONNECT_CODE)",
    )
    node.add_argument(
        "--server",
        help="Atlas engine URL, such as http://127.0.0.1:8700 (fallback: ATLAS_NODE_SERVER)",
    )
    node.add_argument(
        "--token-stdin",
        action="store_true",
        help="read the bearer token from a single line of stdin (fallback: ATLAS_NODE_TOKEN)",
    )
    node.add_argument(
        "--name",
        help="label shown for this machine in Atlas Code (default: this host's name)",
    )
    node.add_argument(
        "--device-id",
        help="stable device id for this node (default: persisted in the profile's node-id file)",
    )
    node.add_argument(
        "--root",
        type=Path,
        help="workspace discovery root for coding.projects (default: home directory)",
    )
    node.add_argument(
        "--once",
        action="store_true",
        help="exit after one connection ends instead of reconnecting",
    )


def _valid_http_url(raw: str) -> str | None:
    trimmed = raw.strip()
    parts = urlsplit(trimmed)
    scheme = parts.scheme.lower()
    try:
        port_ok = parts.port is None or parts.port > 0
    except ValueError:
        port_ok = False
    if (
        scheme not in ("http", "https")
        or not parts.hostname
        or not port_ok
        or any(ch.isspace() or ch in "'\"\\" for ch in trimmed)
    ):
        return None
    return f"{scheme}://{parts.netloc}{parts.path}".rstrip("/")


def decode_connect_code(raw: str) -> tuple[str, str]:
    """Decode an `atlas1_<base64url>` connect code into `(server_url, token)`."""
    trimmed = raw.strip()
    if not trimmed.startswith(_CONNECT_CODE_PREFIX):
        raise ValueError("Connect code must start with 'atlas1_'.")
    encoded = trimmed.removeprefix(_CONNECT_CODE_PREFIX)
    padding = "=" * (-len(encoded) % 4)
    try:
        decoded = base64.urlsafe_b64decode(encoded + padding).decode("utf-8")
        parsed: object = json.loads(decoded)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("Connect code is malformed.") from error
    if not isinstance(parsed, dict):
        raise ValueError("Connect code payload must be a JSON object.")
    fields = cast(dict[str, object], parsed)
    raw_url = fields.get("server_url")
    raw_token = fields.get("token")
    if not isinstance(raw_url, str) or not isinstance(raw_token, str) or not raw_token.strip():
        raise ValueError("Connect code is missing server_url or token.")
    server_url = _valid_http_url(raw_url)
    if server_url is None:
        raise ValueError(f"Connect code contains invalid server_url {raw_url!r}.")
    return server_url, raw_token.strip()


def _write_private_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(staged, path)
    except BaseException:
        with contextlib.suppress(OSError):
            staged.unlink()
        raise


def load_or_create_node_id(path: Path | None = None) -> str:
    """Load the persisted node id from `~/.atlas/node-id`, creating a 0600 file if absent."""
    target = path or (paths.atlas_home() / _NODE_ID_FILENAME)
    try:
        existing = target.read_text(encoding="utf-8").strip()
    except OSError:
        existing = ""
    if existing:
        return existing
    created = f"node-{uuid.uuid4().hex[:12]}"
    _write_private_text(target, created + "\n")
    return created


def resolve_node_config(args: argparse.Namespace) -> NodeConfig:
    """Resolve `NodeConfig` from CLI flags, stdin (if `--token-stdin`), and env fallbacks."""
    code_raw = (args.connect_code or os.environ.get("ATLAS_NODE_CONNECT_CODE") or "").strip()
    server_url: str | None = None
    token: str | None = None

    if code_raw:
        server_url, token = decode_connect_code(code_raw)

    raw_server = (args.server or os.environ.get("ATLAS_NODE_SERVER") or "").strip()
    if raw_server:
        validated = _valid_http_url(raw_server)
        if validated is None:
            raise ValueError(f"Invalid --server URL: {raw_server!r}")
        server_url = validated

    if args.token_stdin:
        stdin_token = sys.stdin.readline().strip()
        if not stdin_token:
            raise ValueError("--token-stdin was passed, but no token arrived on stdin.")
        token = stdin_token
    elif not token:
        env_token = os.environ.get("ATLAS_NODE_TOKEN", "").strip()
        if env_token:
            token = env_token

    if not server_url:
        raise ValueError(
            "Specify --server <url>, --connect-code <atlas1_...>, or ATLAS_NODE_SERVER."
        )
    if not token:
        raise ValueError("Provide a token via --token-stdin, --connect-code, or ATLAS_NODE_TOKEN.")

    device_id = (args.device_id or "").strip() or load_or_create_node_id()
    name = (args.name or "").strip() or socket.gethostname() or device_id
    return NodeConfig(
        server_url=server_url,
        token=token,
        device_id=device_id,
        name=name,
        root=args.root,
        once=bool(args.once),
    )


async def _run_with_signals(config: NodeConfig) -> int:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
            loop.add_signal_handler(sig, stop_event.set)
            installed.append(sig)
    try:
        return await run_node(config, stop_event=stop_event)
    finally:
        for sig in installed:
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.remove_signal_handler(sig)


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Entry point invoked by `atlas cli` for `atlas node`."""
    try:
        config = resolve_node_config(args)
    except ValueError as error:
        parser.exit(2, f"atlas node: {error}\n")
    try:
        code = asyncio.run(_run_with_signals(config))
    except KeyboardInterrupt:
        code = 0
    if code != 0:
        raise SystemExit(code)


__all__ = [
    "add_command",
    "decode_connect_code",
    "load_or_create_node_id",
    "resolve_node_config",
    "run_command",
]
