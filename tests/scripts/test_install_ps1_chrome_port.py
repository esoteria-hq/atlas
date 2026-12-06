"""scripts/install.ps1's port for Atlas's Chrome, as install.sh's (test_install_chrome_port.py):
the one this install chose before, else 8791, or the next one while the engine has it or any
program but this profile's own Atlas's Chrome listens there. On the test PC of
install_ps1_harness.py. Windows only (the windows-engine workflow)."""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_harness import another_program
from tests.scripts.install_ps1_harness import Computer, computer, lines, runs, stand_in, task

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def test_an_engine_given_atlas_chromes_port_leaves_it_and_atlas_chrome_takes_the_next(
    pc: Computer,
) -> None:
    """-Port 8791 on a first install, where Atlas's Chrome would take 8791 too: here the port it
    chose before, as the harness can't hold 8791 itself."""
    (pc.install_dir / "settings").write_bytes(f"chrome_port={pc.engine_port}\n".encode())

    installed = pc.install("-From", str(pc.source), "-Port", str(pc.engine_port), "-Machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    said = lines(installed.stdout)
    moved = (
        f"Atlas's engine has port {pc.engine_port}, so Atlas's Chrome listens on {pc.chrome_port}."
    )
    assert ["note", moved] in said
    assert said[-1] == ["done", f"http://127.0.0.1:{pc.engine_port}"]
    assert pc.settings()["chrome_port"] == str(pc.chrome_port)
    service = runs(task(pc, "chrome"))
    assert service[service.index("--port") + 1] == str(pc.chrome_port)


@pytest.mark.parametrize("kind", ["silent", "banner", "http200"])
def test_a_port_another_program_holds_goes_to_no_atlas_chrome_whatever_it_answers(
    pc: Computer, kind: str
) -> None:
    """8791 held by a program that isn't Atlas's Chrome: here the port Atlas's Chrome chose
    before, as the harness can't hold 8791 itself. Atlas's Chrome takes the next free port, which
    is further on when a test running alongside took the one after it."""
    with another_program(kind) as held:
        ports = f"port={pc.engine_port}\nchrome_port={held}\n"
        (pc.install_dir / "settings").write_bytes(ports.encode())

        installed = pc.install("-From", str(pc.source), "-Machine")
        chosen = int(pc.settings()["chrome_port"])
        rerun = pc.install("-Machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert chosen > held
    moved = (
        f"Another program on this computer has port {held}, so Atlas's Chrome listens on {chosen}."
    )
    assert ["note", moved] in lines(installed.stdout)
    assert "Chrome didn't start" not in installed.stdout
    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert "listens on" not in rerun.stdout
    assert "Chrome didn't start" not in rerun.stdout
    assert pc.settings()["chrome_port"] == str(chosen)
    service = runs(task(pc, "chrome"))
    assert service[service.index("--port") + 1] == str(chosen)


@pytest.mark.parametrize("kind", ["http200", "anyauth"])
def test_a_rerun_whose_port_a_program_answering_its_key_took_since_moves_on(
    pc: Computer, kind: str
) -> None:
    assert pc.install("-From", str(pc.source)).returncode == 0
    saved = pc.install_dir / "settings"
    with another_program(kind) as held:
        was = f"chrome_port={pc.chrome_port}".encode()
        saved.write_bytes(saved.read_bytes().replace(was, f"chrome_port={held}".encode()))

        rerun = pc.install("-Machine")
        chosen = int(pc.settings()["chrome_port"])

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert chosen > held
    moved = (
        f"Another program on this computer has port {held}, so Atlas's Chrome listens on {chosen}."
    )
    assert ["note", moved] in lines(rerun.stdout)


@pytest.mark.parametrize("kind", ["http200", "anyauth"])
def test_a_program_answering_its_key_on_atlas_chromes_port_is_never_taken_for_it(
    pc: Computer, kind: str
) -> None:
    """The program takes the port after the installer chose it, before Atlas's Chrome starts."""
    key = pc.atlas_home / "credentials" / "atlas-chrome.key"
    with another_program(kind, listens_once=key) as held:
        ports = f"port={pc.engine_port}\nchrome_port={held}\n"
        (pc.install_dir / "settings").write_bytes(ports.encode())

        installed = pc.install("-From", str(pc.source), "-Machine")

    assert pc.settings()["chrome_port"] == str(held)
    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert lines(installed.stdout)[-1] == [
        "failed",
        "10",
        "Atlas's Chrome didn't start, so Atlas can't browse the web yet.",
    ]
