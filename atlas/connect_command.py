"""`atlas connect`: the connect code of the Atlas on this computer, which the Atlas app on another
computer pastes in Settings › Where Atlas runs, or on Welcome
(docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md).

A connect code is `atlas1_` then the unpadded base64url of client.json's own two fields,
`{"server_url", "token"}`: one word with no character a shell, a chat or a terminal's line wrap
changes, which the app reads back into the client.json it writes. The token is the one the app on
this computer holds, never a new one, so no app already connected is signed out."""

import argparse
import base64
import ipaddress
import json
import sys
from urllib.parse import urlsplit

from atlas import paths

PREFIX = "atlas1_"


def web_address(address: str) -> str | None:
    """`address` as an engine's address (scheme lowercased, no trailing slash), or None when it
    isn't an http or https address with a host and a port that reads."""
    parts = urlsplit(address.strip())
    scheme = parts.scheme.lower()
    try:
        port_reads = parts.port is None or parts.port > 0
    except ValueError:
        port_reads = False
    if (
        scheme not in ("http", "https")
        or not parts.hostname
        or not port_reads
        or any(c.isspace() or c in "'\"\\" for c in address.strip())
    ):
        return None
    return f"{scheme}://{parts.netloc}{parts.path}".rstrip("/")


def code(server_url: str, token: str) -> str:
    fields = json.dumps({"server_url": server_url, "token": token}, separators=(",", ":"))
    return PREFIX + base64.urlsafe_b64encode(fields.encode()).decode().rstrip("=")


def on_this_computer(server_url: str) -> bool:
    """Whether the engine at `server_url` runs on this computer: its host is a loopback one, any
    of 127.0.0.0/8, ::1 or localhost, as the desktop and the installers tell it
    (tests/this_computer_addresses.json)."""
    host = urlsplit(server_url).hostname or ""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _client_here() -> dict[str, str] | None:
    """The server and token of the Atlas on this computer: set aside while the app here uses
    another computer's, else client.json when it names this computer's own engine."""
    for path in (paths.client_here_file(), paths.client_file()):
        try:
            fields = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        server_url, token = fields.get("server_url"), fields.get("token")
        if (
            fields.get("self_hosted") is True
            and isinstance(server_url, str)
            and isinstance(token, str)
            and token
            and on_this_computer(server_url)
        ):
            return {"server_url": server_url, "token": token}
    return None


def run_command(address: str | None, parser: argparse.ArgumentParser) -> None:
    """Prints the code with how the app reaches this engine: `address`, else the address the app
    on this computer uses. Exit 2 for an address that isn't one, 1 when Atlas isn't set up here."""
    reached = web_address(address) if address is not None else None
    if address is not None and reached is None:
        parser.exit(
            2, f"atlas connect: {address!r} isn't a web address, such as http://192.168.1.20:8700\n"
        )
    here = _client_here()
    if here is None:
        parser.exit(
            1,
            "atlas connect: Atlas isn't set up on this computer yet: install it here, or start "
            "its container, then run this again.\n",
        )
    server_url = reached or here["server_url"]
    out = sys.stdout
    out.write(
        "The connect code of Atlas on this computer. It is the key to your Atlas: share it with "
        "no one, and paste it only in your own Atlas app.\n\n"
    )
    out.write(code(server_url, here["token"]) + "\n\n")
    out.write(
        "In the Atlas app on your other computer, open Settings, then Where Atlas runs, and paste "
        "it under Connect to another computer.\n"
    )
    if on_this_computer(server_url):
        out.write(
            f"It reaches {server_url}, which only this computer can. For another computer, run "
            "atlas connect --address http://<this computer's address>:<port>, its address on your "
            "network or Tailscale.\n"
        )
    elif server_url.startswith("http://"):
        out.write(
            f"The app must reach {server_url}. Over plain http your key and everything Atlas shows "
            "cross the network unencrypted: use it only on your own private network or a VPN such "
            "as Tailscale, and across the internet put HTTPS in front of the engine.\n"
        )
    else:
        out.write(f"The app must reach {server_url}.\n")
