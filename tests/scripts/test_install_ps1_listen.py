"""scripts/install.ps1 -Listen, as install.sh --listen: the engine's task serves on every address of
this PC, so the Atlas app on another computer reaches it at the address given, and the connect code
that app takes is printed at the end and kept out of every file. -NoListen goes back to this PC
only. On the test PC of install_ps1_harness.py. Windows only (the windows-engine workflow)."""

import json
import re
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_ps1_harness import Computer, computer, lines, stand_in

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def rule(pc: Computer) -> str:
    return quoted(pc.task("engine"))


def firewall_command(pc: Computer, install_dir: Path | None = None) -> str:
    """The administrator's command: Windows's own blocks on the install's programs go first, as a
    block wins over an allow; then the engine's rule, by its name, for the engine's Python alone,
    on private and work networks only."""
    install_dir = install_dir or pc.install_dir
    python = install_dir / "python" / "cpython-3.12.13-windows-x86_64-none" / "python.exe"
    pattern = re.sub(r"([\[\]*?`])", r"`\1", str(install_dir)) + "\\*"
    return (
        f"Get-NetFirewallApplicationFilter | Where-Object Program -like {quoted(pattern)} |"
        " Get-NetFirewallRule | Where-Object Action -eq Block | Remove-NetFirewallRule;"
        f" Remove-NetFirewallRule -Name {rule(pc)} -ErrorAction SilentlyContinue;"
        f" New-NetFirewallRule -Name {rule(pc)} -DisplayName {rule(pc)} -Direction Inbound"
        f" -Program {quoted(str(python))} -Protocol TCP -LocalPort {pc.engine_port}"
        " -Profile Private,Domain -Action Allow"
    )


def firewall_removal(pc: Computer) -> str:
    return f"Remove-NetFirewallRule -Name {rule(pc)}"


def engine_host(pc: Computer) -> str:
    serves = re.search(r" serve --host (\S+) --port ", pc.task_definition("engine"))
    assert serves, pc.task_definition("engine")
    return serves[1]


def files_holding(pc: Computer, words: str) -> list[Path]:
    return [
        path
        for path in pc.home.rglob("*")
        if path.is_file() and words.encode() in path.read_bytes()
    ]


def test_listen_serves_on_every_address_and_prints_the_connect_code(pc: Computer) -> None:
    port = pc.engine_port
    code = f"atlas1_secret-for-http://192.168.1.20:{port}"

    installed = pc.install("-From", str(pc.source), "-Listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert engine_host(pc) == "0.0.0.0"
    assert pc.settings()["listen"] == "192.168.1.20"
    assert (
        f"atlas connect --address http://192.168.1.20:{port} ATLAS_HOME={pc.atlas_home}"
        " PYTHONUTF8=1" in pc.log()
    )
    assert code in installed.stdout.splitlines()
    assert (
        f"The engine answers on 192.168.1.20:{port}, and on this computer at 127.0.0.1:{port}."
        in installed.stdout
    )
    assert firewall_command(pc) in installed.stdout
    client = json.loads((pc.atlas_home / "client.json").read_text())
    assert client["server_url"] == f"http://127.0.0.1:{port}"
    assert files_holding(pc, code) == []


def test_a_rerun_keeps_listening_and_no_listen_goes_back_to_this_pc_only(pc: Computer) -> None:
    listened = pc.install("-From", str(pc.source), "--listen", "atlas-box.tail1.ts.net")
    assert listened.returncode == 0, listened.stdout + listened.stderr

    again = pc.install()

    assert again.returncode == 0, again.stdout + again.stderr
    assert engine_host(pc) == "0.0.0.0"
    assert f"atlas1_secret-for-http://atlas-box.tail1.ts.net:{pc.engine_port}" in again.stdout

    back = pc.install("-NoListen")

    assert back.returncode == 0, back.stdout + back.stderr
    assert engine_host(pc) == "127.0.0.1"
    assert pc.settings()["listen"] == ""
    assert "atlas1_" not in back.stdout
    assert f"The engine answers on 127.0.0.1:{pc.engine_port}." in back.stdout
    assert firewall_command(pc) not in back.stdout
    assert firewall_removal(pc) in back.stdout


def test_uninstall_after_listening_says_how_to_remove_the_firewall_rule(pc: Computer) -> None:
    listened = pc.install("-From", str(pc.source), "-Listen", "192.168.1.20")
    assert listened.returncode == 0, listened.stdout + listened.stderr

    removed = pc.install("-Uninstall", "-Machine")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    said = lines(removed.stdout)
    assert any(line[0] == "next" and firewall_removal(pc) in line[1] for line in said), said
    assert said[-1] == ["done", "uninstalled"]


def test_an_install_folder_with_a_quote_is_escaped_in_the_printed_commands(
    pc: Computer,
) -> None:
    folder = pc.home / "AppData" / "Local" / "O'Brien's atlas"
    folder.mkdir()
    shutil.copy(pc.install_dir / "settings", folder / "settings")

    installed = pc.install(
        "-From",
        str(pc.source),
        "-Machine",
        "-Listen",
        "192.168.1.20",
        ATLAS_INSTALL_DIR=str(folder),
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    said = [line[1] for line in lines(installed.stdout) if line[0] == "next"]
    atlas = quoted(str(folder / "code" / ".venv" / "Scripts" / "atlas.exe"))
    assert any(f"& {atlas} connect --address" in line for line in said), said
    assert any(firewall_command(pc, install_dir=folder) in line for line in said), said


def test_without_listen_the_engine_stays_on_this_pc_and_no_code_is_made(pc: Computer) -> None:
    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert engine_host(pc) == "127.0.0.1"
    assert pc.settings()["listen"] == ""
    assert not any(line.startswith("atlas connect") for line in pc.log())
    assert "-Listen" in installed.stdout


def test_with_machine_it_names_the_command_and_prints_no_code(pc: Computer) -> None:
    installed = pc.install("-From", str(pc.source), "-Machine", "-Listen", "192.168.1.20")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "atlas1_" not in installed.stdout
    atlas = pc.install_dir / "code" / ".venv" / "Scripts" / "atlas.exe"
    command = f"& '{atlas}' connect --address http://192.168.1.20:{pc.engine_port}"
    assert any(line[0] == "next" and command in line[1] for line in lines(installed.stdout)), (
        installed.stdout
    )
    assert any(
        line[0] == "next" and firewall_command(pc) in line[1] for line in lines(installed.stdout)
    ), installed.stdout
    assert lines(installed.stdout)[-1] == ["done", f"http://127.0.0.1:{pc.engine_port}"]


def test_where_the_app_here_uses_no_atlas_here_it_says_how_to_get_the_code_later(
    pc: Computer,
) -> None:
    installed = pc.install("-From", str(pc.source), "-Listen", "192.168.1.20", NO_CONNECT_CODE="1")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "atlas1_" not in installed.stdout
    assert f"connect --address http://192.168.1.20:{pc.engine_port}" in installed.stdout
    assert firewall_command(pc) in installed.stdout


@pytest.mark.parametrize(
    "address", ["http://192.168.1.20", "192.168.1.20:8700", "box/atlas", "a box", "it's", "-x", ""]
)
def test_an_address_that_isnt_a_host_is_refused(pc: Computer, address: str) -> None:
    refused = pc.install("-From", str(pc.source), "-Listen", address)

    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "-Listen" in refused.stderr
    assert pc.log() == []
    assert not (pc.install_dir / ".atlas-install").exists()
