"""Kernel facts and isolated user probes for installed-server conformance."""

import http.client
import json
import pwd
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PROBE = """
import json, os, socket, sys
kind, target = sys.argv[1], sys.argv[2]
try:
    if kind == "list":
        print(json.dumps(sorted(os.listdir(target))))
    elif kind == "read":
        open(target, "rb").read(1)
        print('"allowed"')
    elif kind == "connect":
        socket.socket(socket.AF_UNIX).connect(target)
        print('"allowed"')
    elif kind == "pids":
        print(json.dumps(sorted(int(p) for p in os.listdir("/proc") if p.isdigit())))
    elif kind == "broker":
        broker = socket.socket(socket.AF_UNIX)
        broker.connect(target)
        broker.sendall(sys.argv[3].encode() + b"\\n")
        print(broker.makefile().readline())
except PermissionError:
    print('"denied"')
except FileNotFoundError:
    print('"missing"')
except ConnectionRefusedError:
    print('"refused"')
"""


class Failed(Exception):
    pass


def probe(prefix: list[str], kind: str, target: Path, *extra: str) -> Any:
    result = run(
        *prefix, "/usr/bin/python3", "-c", PROBE, kind, str(target), *extra, check=False, cwd="/"
    )
    if result.returncode != 0:
        raise Failed(f"probe failed: {(result.stderr.strip().splitlines() or ['?'])[-1]}")
    return json.loads(result.stdout)


def socket_status(socket_path: Path) -> int | str:
    # As root, waiting out a restart once; a socket that never answered isn't waited on again.
    # As long as profilectl's start waits (`profiles.START_WAIT`): a profile catching up after a
    # restart can be busy past 30 s and is still well.
    deadline = time.monotonic() + (0 if socket_path in _SILENT_SOCKETS else 120)
    while True:
        try:
            connection = _UnixHTTPConnection(socket_path)
            connection.request("GET", "/health")
            return connection.getresponse().status
        except OSError as error:
            if time.monotonic() > deadline:
                _SILENT_SOCKETS.add(socket_path)
                return str(error)
            time.sleep(0.5)


_SILENT_SOCKETS: set[Path] = set()


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path: Path) -> None:
        super().__init__("profile", timeout=5)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(str(self._path))


def user_exists(user: str) -> bool:
    try:
        pwd.getpwnam(user)
    except KeyError:
        return False
    return True


def main_pid(unit: str) -> str:
    pid = unit_property(unit, "MainPID")
    if pid in ("", "0"):
        raise Failed(f"{unit} isn't running")
    return pid


def environ(unit: str) -> dict[str, str]:
    raw = Path(f"/proc/{main_pid(unit)}/environ").read_bytes().decode()
    return dict(entry.split("=", 1) for entry in raw.split("\0") if "=" in entry)


def unit_property(unit: str, name: str) -> str:
    return run("systemctl", "show", "--value", "-p", name, unit).stdout.strip()


def run(
    *command: str, check: bool = True, cwd: str | None = None, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, cwd=cwd, input=stdin)
    if check and result.returncode:
        # What the command said, in CI's log: the exception names only the command.
        sys.stderr.write(result.stderr)
        result.check_returncode()
    return result


def expect(actual: object, expected: object) -> None:
    if actual != expected:
        raise Failed(f"expected {expected!r}, got {actual!r}")
