"""A pasted scripts/install.ps1 (`irm <its address> | iex`) runs main's installer, its steps and
its code at the one commit main is on, which it reads from GitHub's info/refs, and says why when
it can't; on a test PC of stand-ins and a GitHub stand-in (install_ps1_harness.py). Windows only
(the windows-engine workflow)."""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_ps1_harness import (
    GITHUB_REFS,
    GITHUB_REFS_MAIN_FIRST,
    MAIN_COMMIT,
    STEPS,
    Computer,
    computer,
    github,
    lines,
    stand_in,
)

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


def test_pasted_into_powershell_it_installs_and_leaves_that_powershell_open(
    pc: Computer,
) -> None:
    settings = pc.install_dir / "settings"
    settings.write_bytes(f"source={pc.source}\n".encode() + settings.read_bytes())

    pasted = pc.paste()

    assert pasted.stdout.splitlines()[-1] == "still open, exit 0", pasted.stdout + pasted.stderr
    assert "==> Starting the engine and keeping it running" in pasted.stdout
    assert pc.task_state("engine") == "running"
    assert (pc.install_dir / "code" / "VERSION").read_text() == "first\n"


@pytest.mark.parametrize(
    "refs", [GITHUB_REFS, GITHUB_REFS_MAIN_FIRST], ids=["main-among-lookalikes", "main-first"]
)
def test_pasted_it_runs_the_installer_and_steps_of_the_commit_main_is_on(
    pc: Computer, tmp_path: Path, refs: bytes
) -> None:
    settings = pc.install_dir / "settings"
    settings.write_bytes(f"source={pc.source}\n".encode() + settings.read_bytes())

    with github(tmp_path / "github", refs) as hub:
        pasted = pc.paste(script=hub.pasted, ATLAS_INSTALL_PARTS="")

    assert pasted.stdout.splitlines()[-1] == "still open, exit 0", pasted.stdout + pasted.stderr
    at = f"/files/{MAIN_COMMIT}/scripts"
    assert hub.requests == [
        "/repository.git/info/refs?service=git-upload-pack",
        f"{at}/install.ps1",
        *(f"{at}/install-windows/{part}.ps1" for part in STEPS),
    ]
    assert pc.task_state("engine") == "running"
    assert pc.settings()["ref"] == ""


@pytest.mark.parametrize(
    "source",
    [
        "https://github.com/esoteria-hq/atlas",
        "https://github.com/esoteria-hq/atlas.git",
        "https://github.com/esoteria-hq/atlas/",
    ],
)
def test_pasted_with_no_ref_it_fetches_the_code_at_the_commit_main_is_on(
    pc: Computer, tmp_path: Path, source: str
) -> None:
    """Its code from GitHub at MAIN_COMMIT, which GitHub doesn't have: the fetch fails the same
    with or without a network. Atlas's own repository by any of its addresses is the same one."""
    with github(tmp_path / "github") as hub:
        pasted = pc.paste("-From", source, "-Machine", script=hub.pasted, ATLAS_INSTALL_PARTS="")

    assert pasted.stdout.splitlines()[-1] == "still open, exit 6", pasted.stdout + pasted.stderr
    assert lines(pasted.stdout)[-2] == [
        "failed",
        "6",
        f"couldn't fetch Atlas's code from {source} at {MAIN_COMMIT}."
        " Check the address, and that you can reach it.",
    ]
    log = (pc.install_dir / "install.log").read_text(encoding="utf-8")
    assert f"https://github.com/esoteria-hq/atlas/archive/{MAIN_COMMIT}.zip" in log


@pytest.mark.parametrize("flags", [[], ["-Machine"]])
def test_pasted_where_github_names_no_commit_for_main_it_ends_6_and_fetches_nothing_else(
    pc: Computer, tmp_path: Path, flags: list[str]
) -> None:
    refs = GITHUB_REFS.replace(b" refs/heads/main\n", b" refs/heads/trunk\n")

    with github(tmp_path / "github", refs) as hub:
        pasted = pc.paste(*flags, script=hub.pasted, ATLAS_INSTALL_PARTS="")

    assert pasted.stdout.splitlines()[-1] == "still open, exit 6", pasted.stdout + pasted.stderr
    says = (
        "couldn't find the commit Atlas's main branch is on at"
        f" {hub.address}/repository.git/info/refs?service=git-upload-pack: GitHub's reply doesn't"
        " name it."
    )
    if flags:
        assert lines(pasted.stdout)[:-1] == [["failed", "6", says]]
    else:
        assert f"Atlas install: {says}" in pasted.stderr
    assert hub.requests == ["/repository.git/info/refs?service=git-upload-pack"]
    assert not (pc.install_dir / ".atlas-install").exists()


def test_pasted_again_in_the_same_powershell_after_a_failed_fetch_it_looks_main_up_again(
    pc: Computer, tmp_path: Path
) -> None:
    """A paste that found main's commit but couldn't fetch install.ps1 at it leaves nothing the
    next paste in that PowerShell takes for the commit."""
    with github(tmp_path / "github", missing=("install.ps1",)) as hub:
        pasted = pc.paste(script=hub.pasted, times=2, ATLAS_INSTALL_PARTS="")

    assert pasted.stdout.splitlines()[-2:] == ["still open, exit 6", "still open, exit 6"], (
        pasted.stdout + pasted.stderr
    )
    lookup = [
        "/repository.git/info/refs?service=git-upload-pack",
        f"/files/{MAIN_COMMIT}/scripts/install.ps1",
    ]
    assert hub.requests == lookup + lookup
    assert not (pc.install_dir / ".atlas-install").exists()


@pytest.mark.parametrize("flags", [[], ["-Machine"]])
def test_pasted_where_its_steps_cant_be_fetched_it_says_so_and_ends_6(
    pc: Computer, flags: list[str]
) -> None:
    pasted = pc.paste(*flags, ATLAS_INSTALL_PARTS="https://127.0.0.1:9/install-windows")

    assert pasted.stdout.splitlines()[-1] == "still open, exit 6", pasted.stdout + pasted.stderr
    says = "couldn't read its own steps from https://127.0.0.1:9/install-windows (common.ps1): "
    if flags:
        [failed] = lines(pasted.stdout)[:-1]
        assert failed[:2] == ["failed", "6"] and failed[2].startswith(says), pasted.stdout
    else:
        assert f"Atlas install: {says}" in pasted.stderr
    assert not (pc.install_dir / ".atlas-install").exists()


@pytest.mark.parametrize("address", ["http://127.0.0.1:9/install-windows", "ftp://example.com/x"])
def test_steps_named_at_an_address_that_isnt_https_are_refused(pc: Computer, address: str) -> None:
    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=address)

    assert refused.returncode == 6, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "6",
            f"won't read its own steps from {address}: ATLAS_INSTALL_PARTS takes an https://"
            " address or a folder.",
        ]
    ]
    assert not (pc.install_dir / ".atlas-install").exists()
