"""scripts/install.sh's downloads of what Atlas pins (uv, Chrome for Testing): kept only when
their SHA-256 is the one Atlas pins, and fetched over https alone, redirects included; on a test
computer of stand-ins (install_harness.py)."""

import hashlib
import re
import subprocess
import tarfile
from pathlib import Path

from tests.scripts.install_harness import PARTS, SCRIPT, computer, github
from tests.scripts.install_ps1_harness import GITHUB_REFS, MAIN_COMMIT
from tests.waits import HANG_GUARD

[UV_VERSION] = re.findall(r"^UV_VERSION=(\S+)$", (PARTS / "code.sh").read_text(), re.M)
UV_TARGET = "x86_64-unknown-linux-gnu"
UV_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-{UV_TARGET}.tar.gz"


def test_a_downloaded_uv_that_isnt_the_pinned_one_fails_with_1_and_installs_nothing(
    tmp_path: Path,
) -> None:
    """The download is a working uv release in uv's own layout, so only its SHA-256 tells it
    apart from the one Atlas pins."""
    linux = computer(tmp_path)
    del linux.env["ATLAS_INSTALL_UV"]
    release = tmp_path / "uv.tar.gz"
    with tarfile.open(release, "w:gz") as tar:
        tar.add(Path(linux.env["FAKES"]) / "uv", arcname=f"uv-{UV_TARGET}/uv")
    linux.env["UV_RELEASE"] = str(release)

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 1, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1].split("\t") == [
        "failed",
        "1",
        f"the uv downloaded from {UV_URL} isn't the one Atlas pins; nothing was installed.",
    ]
    assert f"download {UV_URL}" in linux.log()
    assert not (linux.install_dir / "uv").exists()
    assert not any(line.startswith("uv ") for line in linux.log())


def test_a_pinned_download_redirected_to_plain_http_is_refused(tmp_path: Path) -> None:
    """The pinned download step uv and Chrome for Testing share, given the right SHA-256: the plain
    http address it is sent to serves that very file, so only https-only fetching stops it."""
    linux = computer(tmp_path)
    path = f"/files/{MAIN_COMMIT}/scripts/install-unix/code.sh"
    pinned = hashlib.sha256((PARTS / "code.sh").read_bytes()).hexdigest()

    with github(GITHUB_REFS, MAIN_COMMIT, to_plain=(path,)) as hub:
        fetched = subprocess.run(
            [
                "bash",
                "-c",
                '. "$0" && fetch_pinned "$1" "$2" "$3"; echo "ended $?"',
                str(SCRIPT),
                f"{hub.address}{path}",
                pinned,
                str(tmp_path / "kept"),
            ],
            env={**linux.env, **hub.reach},
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=linux.home,
        )

    assert fetched.stdout == "ended 1\n", fetched.stdout + fetched.stderr
    assert hub.requests == [path]
    assert hub.plain_requests == []
