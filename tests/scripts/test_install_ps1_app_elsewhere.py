"""scripts/install.ps1 where the Atlas app on this PC uses Atlas on another computer, as install.sh
treats it: its client.json names that computer's address, and only a self-hosted client.json at a
loopback address is this engine's. The file the app set this PC's own aside in (client-here.json)
is pointed at this engine instead, a profile with a token is kept, and a new one is set up so the
app uses this PC. On the test PC of install_ps1_harness.py. Windows only (the windows-engine
workflow)."""

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_ps1_harness import Computer, computer, lines, stand_in

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)

ANOTHER_COMPUTER = {
    "server_url": "http://192.168.1.50:8700",
    "token": "the-other-computers-token",
    "self_hosted": True,
}


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def using_another_computer(pc: Computer) -> Path:
    pc.atlas_home.mkdir()
    client = pc.atlas_home / "client.json"
    client.write_text(json.dumps(ANOTHER_COMPUTER))
    return client


def test_the_set_aside_client_file_is_pointed_at_this_engine_and_client_json_kept(
    pc: Computer,
) -> None:
    client = using_another_computer(pc)
    before = client.read_bytes()
    here = pc.atlas_home / "client-here.json"
    here.write_text(
        json.dumps(
            {"server_url": "http://127.0.0.1:8799", "token": "kept-token", "self_hosted": True}
        )
    )
    (pc.atlas_home / "token.sha256").write_text("kept hash\n")

    installed = pc.install("-From", str(pc.source), "-NoApp", "-Machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert client.read_bytes() == before
    assert json.loads(here.read_text()) == {
        "server_url": f"http://127.0.0.1:{pc.engine_port}",
        "token": "kept-token",
        "self_hosted": True,
    }
    assert any(
        line[0] == "note" and "Settings › Where Atlas runs › Use this PC" in line[1]
        for line in lines(installed.stdout)
    ), installed.stdout
    assert not any(line.startswith("atlas setup") for line in pc.log())


def test_a_profile_with_a_token_keeps_the_app_on_the_other_computer(pc: Computer) -> None:
    client = using_another_computer(pc)
    before = client.read_bytes()
    (pc.atlas_home / "token.sha256").write_text("kept hash\n")

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert client.read_bytes() == before
    assert (pc.atlas_home / "token.sha256").read_text() == "kept hash\n"
    assert not any(line.startswith("atlas setup") for line in pc.log())
    assert "setup --address" in installed.stdout


def test_a_new_profile_here_is_set_up_so_the_app_uses_this_pc(pc: Computer) -> None:
    using_another_computer(pc)

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    setup = f"atlas setup --address http://127.0.0.1:{pc.engine_port} ATLAS_HOME={pc.atlas_home}"
    assert f"{setup} PYTHONUTF8=1" in pc.log()
    client = json.loads((pc.atlas_home / "client.json").read_text())
    assert client["server_url"] == f"http://127.0.0.1:{pc.engine_port}"
    assert client["token"] == "made-by-setup"


@pytest.mark.parametrize(
    "server_url", ["http://127.0.0.1:8799", "http://localhost:8700", "http://[::1]:8700"]
)
def test_a_client_file_at_a_loopback_address_is_this_engines(pc: Computer, server_url: str) -> None:
    pc.atlas_home.mkdir()
    client = pc.atlas_home / "client.json"
    client.write_text(
        json.dumps({"server_url": server_url, "token": "kept-token", "self_hosted": True})
    )

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert json.loads(client.read_text()) == {
        "server_url": f"http://127.0.0.1:{pc.engine_port}",
        "token": "kept-token",
        "self_hosted": True,
    }
    assert not any(line.startswith("atlas setup") for line in pc.log())
