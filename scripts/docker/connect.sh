#!/bin/bash
# Prints what connects the Atlas app on the user's computer to the engine in this container
# (docs/adr/2026-12-03-a-self-hosted-atlas-runs-in-docker.md): one line to paste in a terminal
# there, which writes the client.json the app reads, with this profile's token and the address the
# app reaches the engine at, and leaves it and its folder readable by the user alone, even when they
# were there before. It makes no new token, so an app already connected stays connected.
#
#   docker exec atlas atlas-connect                                  the app on the Docker computer
#   docker exec atlas atlas-connect --address http://<host>:8700     the app on another computer

address=http://127.0.0.1:8700
case "${1:-}" in
  "") ;;
  --address)
    [ $# -eq 2 ] || { echo "usage: atlas-connect [--address http://<host>:<port>]" >&2; exit 2; }
    address=$2
    ;;
  *) echo "usage: atlas-connect [--address http://<host>:<port>]" >&2; exit 2 ;;
esac

exec python3 -I -c '
import ipaddress, json, sys
from urllib.parse import urlsplit

client_file, address = sys.argv[1], sys.argv[2].strip()
parts = urlsplit(address)
try:
    port_reads = parts.port is None or parts.port > 0
except ValueError:
    port_reads = False
if (
    parts.scheme not in ("http", "https")
    or not parts.hostname
    or not port_reads
    or any(c.isspace() or c in "\x27\"\\" for c in address)
):
    print(f"atlas-connect: {address!r} isn\x27t a web address, such as http://192.168.1.20:8700.", file=sys.stderr)
    sys.exit(2)
try:
    token = json.load(open(client_file))["token"]
except (OSError, ValueError, KeyError, TypeError):
    print(
        "atlas-connect: this Atlas has no token for the app yet: start Atlas\x27s container first,"
        " then run this again.",
        file=sys.stderr,
    )
    sys.exit(1)

server_url = f"{parts.scheme}://{parts.netloc}{parts.path}".rstrip("/")
fields = json.dumps({"server_url": server_url, "token": token, "self_hosted": True})
try:
    local = parts.hostname == "localhost" or ipaddress.ip_address(parts.hostname).is_loopback
except ValueError:
    local = False

print("On the computer you use the Atlas app on, paste this line in a terminal:")
print()
print(
    "(umask 077 && mkdir -p ~/.atlas && chmod 700 ~/.atlas"
    f" && printf \x27%s\\n\x27 \x27{fields}\x27 > ~/.atlas/client.json && chmod 600 ~/.atlas/client.json)"
)
print()
print(f"Then open Atlas. It connects to {server_url}, in place of any Atlas it connected to before.")
if not local:
    print(
        f"The app must reach {server_url} from that computer. Over plain http, the token and"
        " everything Atlas shows cross the network unencrypted: use it only on your own private"
        " network or a VPN (such as Tailscale or WireGuard), and across the internet put HTTPS in"
        " front of the engine."
        if parts.scheme == "http"
        else f"The app must reach {server_url} from that computer."
    )
' "${ATLAS_HOME:?ATLAS_HOME names the profile}/client.json" "$address"
