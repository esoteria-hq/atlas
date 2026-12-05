"""scripts/install.sh's steps, a file per topic in scripts/install-unix/: run from a file it reads
them beside it, as the app's copy in its resources does; piped (`curl … | bash`) it reads main's
commit from GitHub's info/refs once and runs install.sh and its steps at that commit, and says why
when it can't; on a test computer of stand-ins and a GitHub stand-in (install_harness.py)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from check_changes import FILE_LIMIT

from tests.scripts.install_harness import PARTS, SCRIPT, Computer, commit, computer, git, github
from tests.scripts.install_ps1_harness import GITHUB_REFS, GITHUB_REFS_MAIN_FIRST, MAIN_COMMIT
from tests.waits import HANG_GUARD

LOOKUP = "/repository.git/info/refs?service=git-upload-pack"


def steps() -> list[str]:
    """The steps install.sh loads, in order."""
    [named] = re.findall(r'^INSTALL_PARTS="([^"]*)"$', SCRIPT.read_text(), re.M)
    return named.split()


def lines(output: str) -> list[list[str]]:
    return [line.split("\t") for line in output.splitlines()]


def run_file(script: Path, linux: Computer, *flags: str) -> subprocess.CompletedProcess[str]:
    """`bash <script> <flags>`, as the app runs its copy."""
    return subprocess.run(
        ["bash", str(script), *flags],
        env=linux.env,
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        cwd=linux.home,
    )


def test_every_step_is_a_file_within_the_size_limit_and_install_sh_loads_each() -> None:
    files = sorted(part.stem for part in PARTS.glob("*.sh"))

    assert sorted(steps()) == files
    for file in [SCRIPT, *PARTS.glob("*.sh")]:
        assert len(file.read_text().splitlines()) <= FILE_LIMIT, file


def test_run_from_a_file_it_reads_its_steps_beside_it(tmp_path: Path) -> None:
    """The app's resources hold install.sh with install-unix/ beside it
    (scripts/package-desktop.mjs), and it runs that copy by its path."""
    linux = computer(tmp_path)
    resources = tmp_path / "Atlas" / "resources"
    resources.mkdir(parents=True)
    shutil.copy(SCRIPT, resources / "install.sh")
    shutil.copytree(PARTS, resources / "install-unix")

    installed = run_file(resources / "install.sh", linux, "--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert lines(installed.stdout)[-1] == ["done", "http://127.0.0.1:8700"]


@pytest.mark.parametrize("flags", [[], ["--machine"]])
def test_run_from_a_file_with_no_steps_beside_it_it_says_so_and_ends_6(
    tmp_path: Path, flags: list[str]
) -> None:
    linux = computer(tmp_path)
    alone = tmp_path / "alone"
    alone.mkdir()
    shutil.copy(SCRIPT, alone / "install.sh")

    refused = run_file(alone / "install.sh", linux, "--from", str(linux.source), *flags)

    assert refused.returncode == 6, refused.stdout + refused.stderr
    says = (
        f"couldn't read its own steps from {alone}/install-unix (common.sh): there is no such file."
    )
    if flags:
        assert lines(refused.stdout) == [["failed", "6", says]]
    else:
        assert refused.stderr == f"Atlas install: {says}\n"
    assert not (linux.install_dir / ".atlas-install").exists()


def test_run_from_a_file_it_takes_no_commit_to_fetch_its_steps_at(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    refused = run_file(SCRIPT, linux, "--pasted-at", MAIN_COMMIT, "--from", str(linux.source))

    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "--pasted-at is not a flag it knows" in refused.stderr


@pytest.mark.parametrize(
    "refs", [GITHUB_REFS, GITHUB_REFS_MAIN_FIRST], ids=["main-among-lookalikes", "main-first"]
)
def test_piped_it_runs_the_installer_and_steps_of_the_commit_main_is_on(
    tmp_path: Path, refs: bytes
) -> None:
    linux = computer(tmp_path)

    with github(refs, MAIN_COMMIT) as hub:
        piped = linux.pipe(hub.piped, "--from", str(linux.source), "--machine", **hub.reach)

    assert piped.returncode == 0, piped.stdout + piped.stderr
    assert lines(piped.stdout)[-1] == ["done", "http://127.0.0.1:8700"]
    at = f"/files/{MAIN_COMMIT}/scripts"
    assert hub.requests == [
        LOOKUP,
        f"{at}/install.sh",
        *(f"{at}/install-unix/{part}.sh" for part in steps()),
    ]


@pytest.mark.parametrize(
    "flags",
    [
        [],
        ["--from", "https://github.com/esoteria-hq/atlas"],
        ["--from", "https://github.com/esoteria-hq/atlas.git"],
        ["--from", "https://github.com/esoteria-hq/atlas/"],
    ],
    ids=["its-own", "by-name", "dot-git", "trailing-slash"],
)
def test_piped_with_no_ref_it_fetches_atlass_code_at_the_commit_main_is_on(
    tmp_path: Path, flags: list[str]
) -> None:
    """Atlas's repository, by any address GitHub takes for it, is this computer's local one (git's
    insteadOf), whose newest commit came after the one GitHub's reply names for main."""
    linux = computer(tmp_path)
    at_main = git(linux.source, "rev-parse", "HEAD")
    commit(linux.source, "after main")
    git(linux.source, "config", "uploadpack.allowAnySHA1InWant", "true")
    for address in ("", ".git", "/"):
        git(
            linux.source,
            "config",
            "--file",
            str(linux.home / ".gitconfig"),
            "--add",
            f"url.{linux.source}.insteadOf",
            f"https://github.com/esoteria-hq/atlas{address}",
        )
    refs = GITHUB_REFS.replace(MAIN_COMMIT.encode(), at_main.encode())

    with github(refs, at_main) as hub:
        piped = linux.pipe(hub.piped, *flags, "--machine", **hub.reach)

    assert piped.returncode == 0, piped.stdout + piped.stderr
    assert ["note", f"Atlas {at_main[:7]}"] in lines(piped.stdout)
    assert (linux.install_dir / "code" / "VERSION").read_text() == "first\n"
    assert "ref=" in (linux.install_dir / "settings").read_text().splitlines()


@pytest.mark.parametrize("flags", [[], ["--machine"]])
def test_piped_where_github_names_no_commit_for_main_it_ends_6_and_fetches_nothing_else(
    tmp_path: Path, flags: list[str]
) -> None:
    linux = computer(tmp_path)
    refs = GITHUB_REFS.replace(b" refs/heads/main\n", b" refs/heads/trunk\n")

    with github(refs, MAIN_COMMIT) as hub:
        piped = linux.pipe(hub.piped, *flags, **hub.reach)

    assert piped.returncode == 6, piped.stdout + piped.stderr
    says = (
        f"couldn't find the commit Atlas's main branch is on at {hub.address}{LOOKUP}:"
        " GitHub's reply doesn't name it."
    )
    if flags:
        assert lines(piped.stdout) == [["failed", "6", says]]
    else:
        assert piped.stderr == f"Atlas install: {says}\n"
    assert hub.requests == [LOOKUP]
    assert not (linux.install_dir / ".atlas-install").exists()


@pytest.mark.parametrize("missing", ["install.sh", "chrome.sh"])
def test_piped_where_a_file_at_main_cant_be_fetched_it_says_which_and_ends_6(
    tmp_path: Path, missing: str
) -> None:
    linux = computer(tmp_path)

    with github(GITHUB_REFS, MAIN_COMMIT, missing=(missing,)) as hub:
        piped = linux.pipe(hub.piped, "--machine", **hub.reach)

    assert piped.returncode == 6, piped.stdout + piped.stderr
    at = f"{hub.address}/files/{MAIN_COMMIT}/scripts"
    says = (
        f"couldn't fetch install.sh from {at}/install.sh"
        if missing == "install.sh"
        else f"couldn't read its own steps from {at}/install-unix (chrome.sh)"
    )
    [failed] = lines(piped.stdout)
    assert failed[:2] == ["failed", "6"] and failed[2].startswith(f"{says}: curl: (22) "), failed
    assert not (linux.install_dir / ".atlas-install").exists()


def test_piped_with_no_network_to_github_it_says_so_and_ends_6(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    with github(GITHUB_REFS, MAIN_COMMIT) as hub:
        script, address, reach = hub.piped, hub.address, hub.reach

    piped = linux.pipe(script, "--machine", **reach)

    assert piped.returncode == 6, piped.stdout + piped.stderr
    [failed] = lines(piped.stdout)
    assert failed[2].startswith(
        f"couldn't find the commit Atlas's main branch is on at {address}{LOOKUP}: curl: (7) "
    ), failed


@pytest.mark.parametrize("address", ["http://127.0.0.1:9/install-unix", "ftp://example.com/x"])
def test_steps_named_at_an_address_that_isnt_https_are_refused(
    tmp_path: Path, address: str
) -> None:
    linux = computer(tmp_path)

    refused = linux.pipe(
        SCRIPT.read_text(), "--from", str(linux.source), "--machine", ATLAS_INSTALL_PARTS=address
    )

    assert refused.returncode == 6, refused.stdout + refused.stderr
    assert lines(refused.stdout) == [
        [
            "failed",
            "6",
            f"won't read its own steps from {address}: ATLAS_INSTALL_PARTS takes an https://"
            " address or a folder.",
        ]
    ]
    assert not (linux.install_dir / ".atlas-install").exists()


@pytest.mark.parametrize("fetch", ["lookup", "install.sh", "chrome.sh"])
def test_piped_a_fetch_redirected_to_plain_http_is_refused_and_ends_6(
    tmp_path: Path, fetch: str
) -> None:
    """The plain http address a fetch is sent to serves the same files, so only fetching over
    https alone stops it."""
    linux = computer(tmp_path)
    at = f"/files/{MAIN_COMMIT}/scripts"
    path, says = {
        "lookup": (LOOKUP, "couldn't find the commit Atlas's main branch is on at {}"),
        "install.sh": (f"{at}/install.sh", "couldn't fetch install.sh from {}"),
        "chrome.sh": (
            f"{at}/install-unix/chrome.sh",
            f"couldn't read its own steps from {{}}{at}/install-unix (chrome.sh)",
        ),
    }[fetch]

    with github(GITHUB_REFS, MAIN_COMMIT, to_plain=(path,)) as hub:
        piped = linux.pipe(hub.piped, "--from", str(linux.source), "--machine", **hub.reach)

    assert piped.returncode == 6, piped.stdout + piped.stderr
    [failed] = lines(piped.stdout)
    where = hub.address if fetch == "chrome.sh" else f"{hub.address}{path}"
    assert failed[:2] == ["failed", "6"], failed
    assert failed[2].startswith(f'{says.format(where)}: curl: (1) Protocol "http" '), failed
    assert hub.plain_requests == []
    assert not (linux.install_dir / ".atlas-install").exists()
