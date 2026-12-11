"""profilectl's commands on the real machine (`--create`, CI only): what each refuses, and
`profilectl reset --next-tester`, refused for another email, then twice over a test profile's own
`atlas forget-everything` and `atlas compact` run as its user with systemd's units stopped, each
run leaving them running, one backup more in its resets folder, the last tester's key refused at
the door and the next tester's let in.
"""

import json
from collections.abc import Callable
from pathlib import Path

from caddy import Caddy
from probes import Failed
from probes import expect as _expect
from probes import run as _run

RESETS = Path("/var/backups/atlas/profiles/rita/resets")
Check = tuple[str, Callable[[], None]]


def checks(caddy: Caddy) -> list[Check]:
    return [
        ("profilectl set-email refuses another profile's email", _set_email_refuses_anothers),
        ("profilectl refuses names that aren't safe Linux user names", _refuses_bad_names),
        ("profilectl refuses a profile that exists", _refuses_existing),
        (
            "profilectl reset refuses another email, and wipes, starts and signs out the profile "
            "twice over",
            lambda: _reset_twice(caddy),
        ),
    ]


def _refuses_bad_names() -> None:
    for bad in ("Alice", "9lives", "a" * 27, "../x", "al_ice", "-x"):
        if _run("profilectl", "create", bad, check=False).returncode == 0:
            raise Failed(f"created {bad!r}")


def _refuses_existing() -> None:
    _expect(_run("profilectl", "create", "alice", check=False).returncode != 0, True)


def _set_email_refuses_anothers() -> None:
    _run("profilectl", "set-email", "alice", "alice@example.com")
    taken = _run("profilectl", "set-email", "bob", "alice@example.com", check=False)
    _expect(taken.returncode != 0, True)


def _reset_twice(caddy: Caddy) -> None:
    key = json.loads(_run("profilectl", "create", "rita", "--json").stdout)["token"]
    _run("profilectl", "set-email", "rita", "rita@example.com")
    units = ("atlas-serve@rita", "atlas-worker@rita")
    wrong = _run("profilectl", "reset", "rita", "--email", "sam@example.com", check=False)
    _expect(wrong.returncode != 0, True)
    for _ in range(2):
        reset = _run(
            "profilectl", "reset", "rita", "--email", "RITA@example.com", "--next-tester", "--json"
        )
        _expect(_run("systemctl", "is-active", *units, check=False).stdout.split(), ["active"] * 2)
        new = json.loads(reset.stdout)["token"]
        _expect((caddy.get("/health", key)[0], caddy.get("/health", new)[0]), (401, 200))
        key = new
    _expect(len([path for path in RESETS.iterdir() if (path / "manifest.json").is_file()]), 2)
    _run("profilectl", "delete", "rita", "--purge")
