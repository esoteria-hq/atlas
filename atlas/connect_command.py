"""`atlas connect`: the connect code of the Atlas on this computer, which the Atlas app on another
computer pastes
(docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md). A connect
code is `atlas1_` then the unpadded base64url of client.json's `{"server_url", "token"}`.
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import ipaddress
import json
import shutil
import socket
import subprocess
import sys
from urllib.parse import urlsplit

from atlas import paths, profile_tokens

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


def _matches_this_profile(token: str) -> bool:
    try:
        stored = paths.token_hash().read_text(encoding="utf-8").strip().lower()
    except OSError:
        return False
    return bool(stored) and hmac.compare_digest(
        stored, hashlib.sha256(token.encode("utf-8")).hexdigest()
    )


def _client_here() -> dict[str, str] | None:
    for path in (paths.client_here_file(), paths.client_file()):
        try:
            fields = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        server_url, token = fields.get("server_url"), fields.get("token")
        if (
            fields.get("self_hosted") is True
            and isinstance(server_url, str)
            and isinstance(token, str)
            and token
            and (on_this_computer(server_url) or _matches_this_profile(token))
        ):
            return {"server_url": server_url, "token": token}
    return None


def _tailscale_ipv4() -> str | None:
    binary = shutil.which("tailscale")
    if not binary:
        return None
    try:
        result = subprocess.run(
            [binary, "ip", "-4"],
            capture_output=True,
            text=True,
            timeout=5,
            env=paths.program_environment(),
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        candidate = line.strip()
        try:
            ipaddress.IPv4Address(candidate)
        except ValueError:
            continue
        return candidate
    return None


def _port_of(server_url: str) -> int:
    try:
        port = urlsplit(server_url).port
    except ValueError:
        return 8700
    return port or 8700


def _installed_listen_address() -> str | None:
    """Return the installer's saved `listen=` value when a native install settings file exists,
    or None if unknown (e.g. Docker or a custom checkout)."""
    if paths.in_docker():
        return None
    settings = paths.install_dir() / "settings"
    try:
        for line in settings.read_text(encoding="utf-8").splitlines():
            if line.startswith("listen="):
                return line.removeprefix("listen=").strip()
    except OSError:
        return None
    return None


def run_command(
    address: str | None,
    parser: argparse.ArgumentParser,
    *,
    new_token: bool = False,
    pair: bool = False,
    device_name: str | None = None,
    tailscale: bool = False,
    ssh: bool = False,
) -> None:
    """Prints the code with how the app reaches this engine: `address`, `--tailscale`, `--ssh`,
    else the address the app on this computer uses. With `--new`, mints a per-device token stored
    only as a hash in `tokens.json`."""
    if pair:
        if not address or new_token or device_name or ssh or tailscale:
            parser.exit(2, "Use atlas connect --pair --address https://your-atlas.example.com\n")
        _pair(address, parser)
        return
    if sum(bool(flag) for flag in (address is not None, tailscale, ssh)) > 1:
        parser.exit(2, "atlas connect: use at most one of --address, --tailscale, or --ssh.\n")
    reached = web_address(address) if address is not None else None
    if address is not None and reached is None:
        parser.exit(
            2, f"atlas connect: {address!r} isn't a web address, such as http://192.168.1.20:8700\n"
        )
    here = _client_here()
    if here is None and not (new_token and profile_tokens.all_token_hashes()):
        parser.exit(
            1,
            "atlas connect: Atlas isn't set up on this computer yet: install it here, or start "
            "its container, then run this again.\n",
        )
    base_url = here["server_url"] if here else "http://127.0.0.1:8700"
    port = _port_of(base_url)

    if tailscale:
        ts_ip = _tailscale_ipv4()
        if ts_ip is None:
            parser.exit(
                1,
                "atlas connect --tailscale: Tailscale isn't running or has no IPv4 address here. "
                "Start Tailscale or pass --address http://<host>:<port>.\n",
            )
        server_url = f"http://{ts_ip}:{port}"
    elif ssh:
        server_url = f"http://127.0.0.1:{port}"
    else:
        server_url = reached or base_url

    token, token_id = _connection_key(here, new_token=new_token, device_name=device_name)

    out = sys.stdout
    out.write(
        "The connect code of Atlas on this computer. It is the key to your Atlas: share it with "
        "no one, and paste it only in your own Atlas app.\n\n"
    )
    out.write(code(server_url, token) + "\n\n")
    if token_id is not None:
        out.write(
            f"Created device token {token_id} ({device_name or 'device'}). "
            f"Revoke it anytime with: atlas token revoke {token_id}\n"
        )
    if ssh:
        user = getpass.getuser()
        host = socket.gethostname()
        out.write(
            "On your other computer, open an SSH tunnel first:\n"
            f"  ssh -N -L {port}:127.0.0.1:{port} {user}@{host}\n"
            "Then paste the connect code above in Settings › Where Atlas runs.\n"
        )
        return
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
    if not on_this_computer(server_url) and _installed_listen_address() == "":
        listen_flag = "-Listen" if sys.platform == "win32" else "--listen"
        out.write(
            f"Note: this computer's Atlas service is currently bound to 127.0.0.1 only. "
            f"Re-run the installer with {listen_flag} <address> to accept network connections, "
            "put a local reverse proxy in front of 127.0.0.1, or use `atlas connect --ssh`.\n"
        )


def _pair(address: str, parser: argparse.ArgumentParser) -> None:
    from atlas import config_profile
    from atlas.harness.wall_clock import utc_now

    issuer = profile_tokens.primary_token_hash()
    if not issuer or not config_profile.self_hosted():
        parser.exit(1, "Run this on the computer running your self-hosted Atlas.\n")
    try:
        ticket = profile_tokens.pairing_code(address, utc_now(), issuer=issuer)
    except ValueError:
        parser.exit(2, "Use the HTTPS address your phone can reach.\n")
    except PermissionError:
        parser.exit(1, "The primary key changed. Run this command again.\n")
    print("Paste this code in Atlas on your phone. Keep it private.")
    print("It works once, for five minutes. A new code replaces this one.\n")
    print(ticket)


def _connection_key(
    here: dict[str, str] | None, *, new_token: bool, device_name: str | None
) -> tuple[str, str | None]:
    if new_token:
        record, token = profile_tokens.create_device_token(device_name or "device")
        return token, record.id
    assert here is not None
    return here["token"], None
