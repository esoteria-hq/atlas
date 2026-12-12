"""`set-key <NAME>`: sets one server-wide API key in /etc/atlas/keys.env, never by hand-editing.

The Google and Microsoft client keys (`GATEWAY_KEYS`) go into /etc/atlas/gateway-secrets.env too,
for the website, and the gateway restarts with them. Esoteria's own billing Stripe keys and its
Accounts Slack webhook (`GATEWAY_ONLY`) go there alone, never to keys.env, which every profile
reads; the gateway and the builder restart with them. So does Atlas's Web Bot Auth key, which
the machine broker reads there too and restarts with (`MACHINES_TOO`).

`ATLAS_VAULT_KEY` takes only a key that opens every profile's Vault holding anything sealed (an
entry, or a secret for commands): each Vault seals under a key derived from it, so another would
lock them. The key they were sealed with can always go back (`VAULT_KEY`).

The value is read hidden from the terminal, or from stdin when piped, and never printed. The file
is replaced atomically and stays root-only (0600); the previous one is kept as keys.env.prev.
Then every profile's API and worker restart (`profilectl restart`) and the conformance suite's
read-only checks run as the smoke check, once a restarted gateway listens again (a few seconds,
during which every check through it would fail).
"""

import getpass
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

KEYS = Path("/etc/atlas/keys.env")
GATEWAY_SECRETS = Path("/etc/atlas/gateway-secrets.env")
GATEWAY_KEYS = {
    "GOOGLE_OAUTH_CLIENT_ID",
    "GOOGLE_OAUTH_CLIENT_SECRET",
    "MS_OAUTH_CLIENT_ID",
    "MS_OAUTH_CLIENT_SECRET",
}
GATEWAY_ONLY = {
    "BILLING_STRIPE_SECRET_KEY",
    "BILLING_STRIPE_WEBHOOK_SECRET",
    "ACCOUNTS_SLACK_WEBHOOK",
    "WEB_BOT_AUTH_KEY",
}
# Of those, what the machine broker reads too (atlas-machines.service): Atlas's Web Bot Auth key,
# which it hands to each booting cloud computer.
MACHINES_TOO = {"WEB_BOT_AUTH_KEY"}
# The key every profile's Vault derives its own from, and where the profiles' databases are
# (`atlas.paths.PROFILE_HOMES`). This script runs on the system Python; the release's own Python
# checks a key against each Vault (`atlas.store.vault.opens_with`).
VAULT_KEY = "ATLAS_VAULT_KEY"
PROFILE_HOMES = Path("/srv/atlas/profiles")
RELEASE_PYTHON = Path(__file__).resolve().parents[2] / ".venv" / "bin" / "python"
_LOCKED = """
import base64, binascii, sqlite3, sys
from contextlib import closing
from pathlib import Path
from atlas.store.vault import holds_sealed, opens_with

text = sys.stdin.read().strip()
try:
    server_key = base64.urlsafe_b64decode(text)
except (binascii.Error, ValueError):
    server_key = b""
for database in sys.argv[1:]:
    try:
        uri = Path(database).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as profile:
            readable = (
                opens_with(profile, server_key)
                if len(server_key) == 32
                else not holds_sealed(profile)
            )
    except sqlite3.Error:
        readable = False
    if not readable:
        print(Path(database).parent.parent.name)
"""
CONFORMANCE = Path(__file__).resolve().parent / "conformance" / "run.py"
GATEWAY_SOCKET = Path("/run/atlas-gateway/gateway.sock")
# How long a restarted gateway gets to listen again before the smoke check runs anyway.
GATEWAY_WAIT = 60.0
NAME = re.compile(r"[A-Z][A-Z0-9_]*")
# What keys are made of; anything else is more likely a wrong paste.
VALUE = re.compile(r"[A-Za-z0-9._~+/=:@-]+")


def main(argv: list[str]) -> None:
    if os.geteuid() != 0:
        sys.exit("set-key: run as root")
    if len(argv) != 1 or not NAME.fullmatch(argv[0]):
        sys.exit("usage: set-key NAME   (NAME in upper snake case, e.g. DEEPGRAM_API_KEY)")
    name = argv[0]
    value = getpass.getpass(f"{name}: ") if sys.stdin.isatty() else sys.stdin.read()
    value = value.removesuffix("\n").removesuffix("\r")
    if not VALUE.fullmatch(value):  # also refuses a second line
        sys.exit(f"set-key: {name} not set: the value must be one line of key characters")
    if name == VAULT_KEY and (locked := _vaults_it_would_lock(value)):
        sys.exit(
            f"set-key: {name} not changed: it doesn't open the Vaults of {', '.join(locked)}, "
            "which hold entries or secrets sealed under another key. Set the key they were "
            "sealed with."
        )
    if name in GATEWAY_ONLY:
        _write(GATEWAY_SECRETS, name, value)
        units = ["atlas-gateway", "atlas-builder", *(["atlas-machines"] * (name in MACHINES_TOO))]
        subprocess.run(["systemctl", "restart", *units], check=True)
        print(f"{name} set for {', '.join(units)}", flush=True)
        _listening(GATEWAY_SOCKET, GATEWAY_WAIT)
        smoke = subprocess.run([sys.executable, str(CONFORMANCE), "--quiet"], check=False)
        sys.exit(smoke.returncode)
    _write(KEYS, name, value)
    if name in GATEWAY_KEYS:
        _write(GATEWAY_SECRETS, name, value)
        subprocess.run(["systemctl", "restart", "atlas-gateway"], check=True)
    print(f"{name} set; restarting profiles", flush=True)
    subprocess.run(["profilectl", "restart"], check=True)
    if name in GATEWAY_KEYS:
        _listening(GATEWAY_SOCKET, GATEWAY_WAIT)
    smoke = subprocess.run([sys.executable, str(CONFORMANCE), "--quiet"], check=False)
    sys.exit(smoke.returncode)


def _vaults_it_would_lock(value: str) -> list[str]:
    """The profiles whose Vault holds something sealed that `value` wouldn't open, by name; one
    whose database can't be read counts among them."""
    databases = sorted(PROFILE_HOMES.glob("*/.atlas/atlas.db"))
    if not databases:
        return []
    checked = subprocess.run(
        [str(RELEASE_PYTHON), "-c", _LOCKED, *map(str, databases)],
        input=value,
        capture_output=True,
        text=True,
        check=False,
    )
    if checked.returncode != 0:
        sys.exit(
            f"set-key: {VAULT_KEY} not changed: the Vaults couldn't be checked\n{checked.stderr}"
        )
    return checked.stdout.split()


def _listening(path: Path, wait: float) -> None:
    """Back once the socket at `path` takes a connection, or after `wait` seconds."""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_UNIX) as probe:
            try:
                probe.connect(str(path))
                return
            except OSError:
                time.sleep(0.25)


def _write(keys: Path, name: str, value: str) -> None:
    lines = keys.read_text().splitlines() if keys.exists() else []
    kept = [line for line in lines if not line.startswith(f"{name}=")]
    contents = "\n".join([*kept, f"{name}={value}"]) + "\n"
    previous = keys.with_name(keys.name + ".prev")
    staged = keys.with_name(keys.name + ".next")
    for path, text in ((previous, "\n".join(lines) + "\n" if lines else ""), (staged, contents)):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as file:
            os.fchown(file.fileno(), 0, 0)
            os.fchmod(file.fileno(), 0o600)
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
    os.replace(staged, keys)


if __name__ == "__main__":
    main(sys.argv[1:])
