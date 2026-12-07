"""Whether an Atlas at an address runs on this computer, as each of its four tellers tells it: atlas
connect, install.sh and install.ps1 here, and the desktop in
desktop/tests/shared/where-atlas-runs.test.ts. All pass the shared examples in
`tests/this_computer_addresses.json`, so one that drifts from the others fails."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from atlas.connect_command import on_this_computer

ROOT = Path(__file__).resolve().parents[1]
_EXAMPLES = json.loads((ROOT / "tests" / "this_computer_addresses.json").read_text())
EXAMPLES = [
    pytest.param(each["address"], here, id=f"{each['address']} ({each['kind']})")
    for here, key in ((True, "this_computer"), (False, "elsewhere"))
    for each in _EXAMPLES[key]
]
POWERSHELL = shutil.which("powershell.exe") or shutil.which("pwsh")


def client_file(folder: Path, address: str) -> Path:
    client = folder / "client.json"
    client.write_text(json.dumps({"server_url": address, "token": "t", "self_hosted": True}))
    return client


@pytest.mark.parametrize(("address", "here"), EXAMPLES)
def test_atlas_connect(address: str, here: bool) -> None:
    assert on_this_computer(address) is here


@pytest.mark.skipif(sys.platform == "win32", reason="install.sh runs on a Mac or Linux")
@pytest.mark.parametrize(("address", "here"), EXAMPLES)
def test_install_sh(address: str, here: bool, tmp_path: Path) -> None:
    told = subprocess.run(
        [
            "bash",
            "-c",
            '. "$0"; python="$1"; names_this_engine "$2"',
            str(ROOT / "scripts" / "install.sh"),
            sys.executable,
            str(client_file(tmp_path, address)),
        ],
        check=False,
    )
    assert told.returncode == (0 if here else 1)


@pytest.mark.skipif(POWERSHELL is None, reason="install.ps1 runs in PowerShell")
@pytest.mark.parametrize(("address", "here"), EXAMPLES)
def test_install_ps1(address: str, here: bool, tmp_path: Path) -> None:
    assert POWERSHELL is not None
    profile = ROOT / "scripts" / "install-windows" / "profile.ps1"
    told = subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-Command",
            f". '{profile}'; Test-NamesThisEngine '{client_file(tmp_path, address)}'",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert told.stdout.strip() == str(here), told.stdout + told.stderr
