"""scripts/install.sh gives Atlas's browser scripts the playwright-core run_code's lockfile pins."""

import json
from pathlib import Path

from tests.scripts.install_harness import Computer, commit, computer, integrity, packed

VERSION = "9.2.0"
TARBALL = f"https://registry.npmjs.org/playwright-core/-/playwright-core-{VERSION}.tgz"


def pinned_on(linux: Computer, registry: Path, served: bytes | None = None) -> None:
    tarball = packed("playwright-core", VERSION)
    registry.mkdir()
    (registry / f"playwright-core-{VERSION}.tgz").write_bytes(served or tarball)
    run_code = linux.source / "cloud_computer" / "run_code"
    run_code.mkdir(parents=True)
    lock = {
        "name": "atlas-run-code",
        "lockfileVersion": 3,
        "requires": True,
        "packages": {
            "": {"name": "atlas-run-code", "dependencies": {"playwright-core": VERSION}},
            "node_modules/playwright-core": {
                "version": VERSION,
                "resolved": TARBALL,
                "integrity": integrity(tarball),
                "license": "Apache-2.0",
            },
        },
    }
    (run_code / "package-lock.json").write_text(json.dumps(lock, indent=2) + "\n")
    commit(linux.source, "pins the browser scripts' playwright-core")
    linux.env["NPM_PACKAGES"] = str(registry)


def installed(linux: Computer) -> Path:
    return linux.install_dir / "code/cloud_computer/run_code/node_modules/playwright-core"


def test_browser_scripts_get_the_playwright_core_their_lockfile_pins_with_its_license(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned_on(linux, tmp_path / "registry")

    first = linux.install("--from", str(linux.source), "--machine")
    again = linux.install("--from", str(linux.source), "--machine")

    assert first.returncode == 0, first.stdout + first.stderr
    assert again.returncode == 0, again.stdout + again.stderr
    assert json.loads((installed(linux) / "package.json").read_text())["version"] == VERSION
    assert (installed(linux) / "LICENSE").read_text() == "playwright-core's license\n"
    assert linux.log().count(f"download {TARBALL}") == 1


def test_a_playwright_core_that_isn_t_the_one_pinned_is_left_out_and_the_install_says_so(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned_on(linux, tmp_path / "registry", served=packed("playwright-core", "6.6.6"))

    done = linux.install("--from", str(linux.source), "--machine")

    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert not installed(linux).exists()
    assert (
        "note\tAtlas couldn't download playwright-core, which it runs browser scripts with, so"
        " it can't run one yet. Run this again to try once more."
    ) in done.stdout.splitlines()
