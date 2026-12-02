#!/usr/bin/env python3
"""Proves the image holds 1Password and Bitwarden for its Chrome, as root, with the service's own
environment (it imports `cloud_computer.chrome`):

    password_managers.py --key <the key the user's profile sends>

Each is unpacked under /opt/cloud-computer/extensions with its publisher's key, so Chrome names it
by its Chrome Web Store ID; the image's Chrome loads both under those IDs; the service reports both
installed and neither connected before the user connects one; and no command, nor the terminal's
user, sees the managers' saved state
(docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md,
docs/adr/2026-11-15-commands-never-read-the-saved-sign-ins.md).
"""

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from cloud_computer.chrome import EXTENSIONS, extension_id

MANAGERS = {
    "1password": "aeblfdkhhhdcdjpifhhbdiojplfjncoa",
    "bitwarden": "nngceckbapebfimnlniiiahkandclblb",
}
PYTHON = "/opt/cloud-computer/current/.venv/bin/python"
SERVICE = "http://127.0.0.1:8790"
ASKER = {"session_id": "password-managers", "task_id": "password-managers", "trigger": "chat"}

# Run as Chrome's user: the image's Chrome on a new profile, and the extensions it loaded.
_LOADED = """
import asyncio, json, sys, tempfile
from pathlib import Path
from cloud_computer.chrome import Chrome

async def loaded():
    with tempfile.TemporaryDirectory() as folder:
        chrome = Chrome(Path(folder) / "profile", headless=True)
        await chrome.start()
        try:
            return sorted(chrome.extensions)
        finally:
            await chrome.close()

print(json.dumps(asyncio.run(loaded())))
"""


def on_the_image(key: str) -> None:
    for name, ext_id in MANAGERS.items():
        folder = EXTENSIONS / name
        manifest = json.loads((folder / "manifest.json").read_text())
        assert manifest["manifest_version"] == 3, f"{name} isn't Manifest V3"
        assert extension_id(folder) == ext_id, f"{name} would load as {extension_id(folder)}"
        owner = subprocess.run(
            ["stat", "-c", "%U", str(folder)], capture_output=True, text=True, check=True
        )
        assert owner.stdout.strip() == "cc-browser", f"{name} belongs to {owner.stdout.strip()}"


def chrome_loads_them(key: str) -> None:
    run = subprocess.run(
        ["runuser", "-u", "cc-browser", "--", PYTHON, "-c", _LOADED],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        cwd="/tmp",
    )
    assert run.returncode == 0, run.stderr
    loaded = set(json.loads(run.stdout.strip().splitlines()[-1]))
    assert set(MANAGERS.values()) <= loaded, f"Chrome loaded only {sorted(loaded)}"


def the_service_reports_them(key: str) -> None:
    deadline = time.monotonic() + 120
    while not _answers(key):
        assert time.monotonic() < deadline, "the service didn't start within 2 minutes"
        time.sleep(1)
    request = urllib.request.Request(
        f"{SERVICE}/browser/password-managers",
        data=json.dumps(ASKER).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        managers = json.loads(response.read())["managers"]
    assert managers == [
        {
            "name": name,
            "installed": True,
            "connected": False,
            "unlocked": False,
            "stays_unlocked": False,
        }
        for name in MANAGERS
    ], managers


def _answers(key: str) -> bool:
    request = urllib.request.Request(
        f"{SERVICE}/challenges", headers={"Authorization": f"Bearer {key}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status == 200
    except OSError:
        return False


def commands_never_see_their_state(key: str) -> None:
    store = Path("/data/password-managers")
    assert store.is_dir(), "the service made no store for the managers' state"
    command = f"ls {store} >/dev/null 2>&1 && echo seen || echo unseen"
    request = urllib.request.Request(
        f"{SERVICE}/terminal/run",
        data=json.dumps({**ASKER, "folder": "~", "timeout": 30, "command": command}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        ran = json.loads(response.read())
    assert ran["output"] == "unseen\n", ran
    listed = subprocess.run(
        ["runuser", "-u", "cc-terminal", "--", "ls", str(store)],
        capture_output=True,
        check=False,
    )
    assert listed.returncode != 0, "the terminal's user can read the password managers' state"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", required=True, help="the key the user's profile sends")
    key = parser.parse_args().key
    failed = 0
    for name, run in (
        ("the password managers are on the image under their store IDs", on_the_image),
        ("the image's Chrome loads both password managers", chrome_loads_them),
        ("the service reports both installed, neither connected", the_service_reports_them),
        (
            "no command, nor the terminal's user, sees the password managers' state",
            commands_never_see_their_state,
        ),
    ):
        try:
            run(key)
        except (AssertionError, KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
            failed += 1
            print(f"FAIL  {name}: {error}")
        else:
            print(f"ok    {name}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
