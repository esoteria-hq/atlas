"""The desktop's node_modules holds bun.lock's packages and nothing else, wherever installed."""

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from desktop_packages import find_bun, install, strays

LOCK = """{
  "lockfileVersion": 2,
  "workspaces": { "": { "name": "atlas-desktop", "dependencies": { "react": "^19.0.0", }, }, },
  "packages": {
    "react": ["react@19.2.0", "", {}, "sha512-x"],
    "@testing-library/dom": ["@testing-library/dom@10.4.2", "", {}, "sha512-y"],
    "@testing-library/dom/aria-query": ["aria-query@5.3.0", "", {}, "sha512-z"],
  }
}
"""


def package(desktop: Path, path: str) -> None:
    folder = desktop / "node_modules" / path
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({"name": path.rsplit("node_modules/", 1)[-1]}))


def desktop_as_locked(root: Path) -> Path:
    desktop = root / "desktop"
    desktop.mkdir(parents=True)
    (desktop / "bun.lock").write_text(LOCK)
    for path in ("react", "@testing-library/dom", "@testing-library/dom/node_modules/aria-query"):
        package(desktop, path)
    (desktop / "node_modules" / ".bin").mkdir()
    return desktop


def fake_bun(root: Path) -> Path:
    bun = root / "bun"
    bun.write_text(
        '#!/bin/sh\necho "$*" >> "$(dirname "$0")/installs.txt"\nmkdir -p node_modules/react\n'
    )
    bun.chmod(0o755)
    return bun


def test_a_tree_installed_from_the_lockfile_has_no_strays(tmp_path: Path) -> None:
    assert strays(desktop_as_locked(tmp_path)) == []


def test_a_package_the_lockfile_dropped_is_a_stray_at_the_top_scoped_or_nested(
    tmp_path: Path,
) -> None:
    desktop = desktop_as_locked(tmp_path)
    package(desktop, "vitest")
    package(desktop, "@vitest/expect")
    package(desktop, "react/node_modules/scheduler")

    assert strays(desktop) == ["@vitest/expect", "react/scheduler", "vitest"]


def test_strays_are_installed_afresh(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    desktop = desktop_as_locked(tmp_path)
    package(desktop, "vitest")

    assert install(desktop, fake_bun(tmp_path))

    assert not (desktop / "node_modules" / "vitest").exists()
    assert (tmp_path / "installs.txt").read_text() == "install --frozen-lockfile --silent\n"
    assert "holds packages bun.lock doesn't (vitest): installing afresh" in capfd.readouterr().out


def test_a_tree_that_matches_is_kept_and_brought_up_to_the_lockfile(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    desktop = desktop_as_locked(tmp_path)

    assert install(desktop, fake_bun(tmp_path))

    assert (desktop / "node_modules" / ".bin").is_dir()
    assert (tmp_path / "installs.txt").read_text() == "install --frozen-lockfile --silent\n"
    assert capfd.readouterr().out == ""


def test_a_missing_tree_is_installed(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    (desktop / "bun.lock").write_text(LOCK)

    assert install(desktop, fake_bun(tmp_path))

    assert (desktop / "node_modules" / "react").is_dir()
    assert "desktop/node_modules is missing: installing it" in capfd.readouterr().out


def test_a_failed_install_fails(tmp_path: Path) -> None:
    desktop = desktop_as_locked(tmp_path)
    bun = tmp_path / "bun"
    bun.write_text("#!/bin/sh\nexit 1\n")
    bun.chmod(0o755)

    assert not install(desktop, bun)


def test_find_bun_falls_back_to_pinned_install_when_absent_from_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_which(_name: str) -> str | None:
        return None

    def fake_home() -> Path:
        return tmp_path

    monkeypatch.setattr(shutil, "which", no_which)
    monkeypatch.setattr(Path, "home", staticmethod(fake_home))

    assert find_bun() is None

    exe = "bun.exe" if sys.platform == "win32" else "bun"
    pinned = tmp_path / ".bun" / "bin" / exe
    pinned.parent.mkdir(parents=True)
    pinned.write_text("#!/bin/sh\nexit 0\n")
    pinned.chmod(0o755)

    assert find_bun() == pinned


def test_orca_yaml_sets_up_python_and_desktop_before_agent_starts() -> None:
    repo = Path(__file__).resolve().parents[2]
    config: dict[str, Any] = yaml.safe_load((repo / "orca.yaml").read_text())

    assert set(config) <= {"scripts", "setupAgentStartupPolicy"}
    assert config["setupAgentStartupPolicy"] == "wait-for-setup"
    setup: str = config["scripts"]["setup"]
    setup_lines = [line.strip() for line in setup.splitlines() if line.strip()]
    assert setup_lines == [
        "uv sync --locked",
        "node scripts/install-bun.mjs",
        "uv run python scripts/desktop_packages.py",
    ]
