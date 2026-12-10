"""scripts/install.sh's port for Atlas's Chrome: the one this install chose before, else 8791, or
the next one while the engine has it or any program but this profile's own Atlas's Chrome
listens there."""

import shlex
from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    Computer,
    a_program,
    another_program,
    computer,
    unit_lines,
)


def settings(computer: Computer) -> dict[str, str]:
    lines = (computer.install_dir / "settings").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_where_another_users_atlas_chrome_holds_8791_this_one_takes_the_next_port(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["FOREIGN_PORTS"] = "8791 8792"

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert (
        "note\tAnother program on this computer has port 8791, so Atlas's Chrome listens on 8793."
        in installed.stdout
    )
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8793"
    assert f"atlas chrome set-up --port 8793 ATLAS_HOME={linux.atlas_home}" in linux.log()
    assert settings(linux)["chrome_port"] == "8793"


def test_a_rerun_keeps_the_port_its_own_chrome_answers_on(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["FOREIGN_PORTS"] = "8791"
    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FOREIGN_PORTS"] = ""

    rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8792"
    assert settings(linux)["chrome_port"] == "8792"
    assert "listens on" not in rerun.stdout


def test_a_rerun_whose_port_another_users_chrome_took_since_moves_to_the_next(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    assert settings(linux)["chrome_port"] == "8791"
    linux.env["FOREIGN_PORTS"] = "8791"

    rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert settings(linux)["chrome_port"] == "8792"
    assert f"atlas chrome set-up --port 8792 ATLAS_HOME={linux.atlas_home}" in linux.log()


@pytest.mark.parametrize("kind", ["silent", "banner", "http200"])
def test_a_port_another_program_holds_goes_to_no_atlas_chrome_whatever_it_answers(
    tmp_path: Path, kind: str
) -> None:
    linux = computer(tmp_path)
    with another_program(kind) as held:
        linux.install_dir.mkdir(parents=True)
        (linux.install_dir / "settings").write_text(f"chrome_port={held}\n")
        linux.env["REAL_PORTS"] = str(held)

        installed = linux.install("--from", str(linux.source), "--machine")
        rerun = linux.install("--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        f"note\tAnother program on this computer has port {held}, so Atlas's Chrome listens on "
        f"{held + 1}." in installed.stdout
    )
    assert f"atlas chrome set-up --port {held + 1} ATLAS_HOME={linux.atlas_home}" in linux.log()
    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert "listens on" not in rerun.stdout
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == str(held + 1)
    assert settings(linux)["chrome_port"] == str(held + 1)


@pytest.mark.parametrize("kind", ["http200", "anyauth"])
def test_a_rerun_whose_port_a_program_answering_its_key_took_since_moves_to_the_next(
    tmp_path: Path, kind: str
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    saved = linux.install_dir / "settings"
    with another_program(kind) as held:
        saved.write_text(saved.read_text().replace("chrome_port=8791", f"chrome_port={held}"))
        linux.env["REAL_PORTS"] = str(held)

        rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert (
        f"note\tAnother program on this computer has port {held}, so Atlas's Chrome listens on "
        f"{held + 1}." in rerun.stdout
    )
    assert settings(linux)["chrome_port"] == str(held + 1)


@pytest.mark.parametrize("kind", ["http200", "anyauth"])
def test_a_program_answering_its_key_on_atlas_chromes_port_is_never_taken_for_it(
    tmp_path: Path, kind: str
) -> None:
    """The program takes the port after the installer chose it, before Atlas's Chrome starts."""
    linux = computer(tmp_path)
    a_program(
        linux,
        "sleep",
        '[ "$1" = 1 ] || [ "$1" = 0.15 ] || exec "$(dirname "$FAKES")/host-tools/sleep" "$@"\n',
    )
    key = linux.atlas_home / "credentials" / "atlas-chrome.key"
    with another_program(kind, listens_once=key) as held:
        linux.install_dir.mkdir(parents=True)
        (linux.install_dir / "settings").write_text(f"chrome_port={held}\n")
        linux.env["REAL_PORTS"] = str(held)

        installed = linux.install("--from", str(linux.source), "--machine")

    assert settings(linux)["chrome_port"] == str(held)
    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert (
        "failed\t10\tAtlas's Chrome didn't start, so Atlas can't browse the web yet."
        in installed.stdout
    )


def test_an_engine_given_8791_leaves_it_and_atlas_chrome_takes_the_next_port(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--port", "8791", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8791"
    assert (
        "note\tAtlas's engine has port 8791, so Atlas's Chrome listens on 8792." in installed.stdout
    )
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8792"
    assert (settings(linux)["port"], settings(linux)["chrome_port"]) == ("8791", "8792")


def test_a_rerun_giving_the_engine_atlas_chromes_port_moves_atlas_chrome_on(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    assert settings(linux)["chrome_port"] == "8791"

    rerun = linux.install("--port", "8791", "--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert (settings(linux)["port"], settings(linux)["chrome_port"]) == ("8791", "8792")
    assert f"atlas chrome set-up --port 8792 ATLAS_HOME={linux.atlas_home}" in linux.log()
