"""scripts/install.sh where the Atlas app on this computer uses Atlas on another computer: its
client.json names that computer's address, and only a self-hosted client.json at a loopback
address is this engine's. The file the app set this computer's own aside in (client-here.json) is
pointed at this engine instead, a profile with a token is kept, and a new one is set up so the app
uses this computer. On the test computer of install_harness.py."""

import json
import stat
from pathlib import Path

import pytest

from tests.scripts.install_harness import Computer, computer

ANOTHER_COMPUTER = {
    "server_url": "http://192.168.1.50:8700",
    "token": "the-other-computers-token",
    "self_hosted": True,
}


def using_another_computer(machine: Computer) -> Path:
    machine.atlas_home.mkdir()
    client = machine.atlas_home / "client.json"
    client.write_text(json.dumps(ANOTHER_COMPUTER))
    return client


@pytest.mark.parametrize(
    ("os_name", "switch"), [("Linux", "Use this computer"), ("Darwin", "Use this Mac")]
)
def test_the_set_aside_client_file_is_pointed_at_this_engine_and_client_json_kept(
    tmp_path: Path, os_name: str, switch: str
) -> None:
    machine = computer(tmp_path, os_name)
    client = using_another_computer(machine)
    before = client.read_bytes()
    here = machine.atlas_home / "client-here.json"
    here.write_text(
        json.dumps(
            {"server_url": "http://127.0.0.1:8799", "token": "kept-token", "self_hosted": True}
        )
    )
    (machine.atlas_home / "token.sha256").write_text("kept hash\n")

    installed = machine.install("--from", str(machine.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert client.read_bytes() == before
    assert json.loads(here.read_text()) == {
        "server_url": "http://127.0.0.1:8700",
        "token": "kept-token",
        "self_hosted": True,
    }
    assert stat.S_IMODE(here.stat().st_mode) == 0o600
    assert f"Settings › Where Atlas runs › {switch}" in installed.stdout
    assert not any(line.startswith("atlas setup") for line in machine.log())


def test_a_profile_with_a_token_keeps_the_app_on_the_other_computer(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    client = using_another_computer(linux)
    before = client.read_bytes()
    (linux.atlas_home / "token.sha256").write_text("kept hash\n")

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert client.read_bytes() == before
    assert (linux.atlas_home / "token.sha256").read_text() == "kept hash\n"
    assert not any(line.startswith("atlas setup") for line in linux.log())
    assert "atlas setup --address" in installed.stdout


def test_a_new_profile_here_is_set_up_so_the_app_uses_this_computer(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    using_another_computer(linux)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        f"atlas setup --address http://127.0.0.1:8700 ATLAS_HOME={linux.atlas_home}" in linux.log()
    )
    client = json.loads((linux.atlas_home / "client.json").read_text())
    assert client["server_url"] == "http://127.0.0.1:8700"
    assert client["token"] == "made-by-setup"


@pytest.mark.parametrize(
    "server_url", ["http://127.0.0.1:8799", "http://localhost:8700", "http://[::1]:8700"]
)
def test_a_client_file_at_a_loopback_address_is_this_engines(
    tmp_path: Path, server_url: str
) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    client = linux.atlas_home / "client.json"
    client.write_text(
        json.dumps({"server_url": server_url, "token": "kept-token", "self_hosted": True})
    )

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert json.loads(client.read_text()) == {
        "server_url": "http://127.0.0.1:8700",
        "token": "kept-token",
        "self_hosted": True,
    }
    assert not any(line.startswith("atlas setup") for line in linux.log())
