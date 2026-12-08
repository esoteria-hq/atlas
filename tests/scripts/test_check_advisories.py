"""The advisory check reads what Atlas ships and fails on its high and critical advisories only."""

import json
from pathlib import Path

import check_advisories
import pytest
from check_advisories import Package, Record, desktop_packages, findings, report

LOCK = """{
  "lockfileVersion": 1,
  "workspaces": { "": {
    "name": "atlas-desktop",
    "dependencies": { "updater": "^1.0.0", "@scope/ui": "^2.0.0", },
    "devDependencies": { "electron": "^44.0.0", "builder": "^26.0.0", },
  }, },
  "packages": {
    "updater": ["updater@1.2.0", "", { "dependencies": { "semver": "^7.0.0", "yaml": "^2" } }, "x"],
    "updater/semver": ["semver@7.7.3", "", {}, "x"],
    "semver": ["semver@6.3.1", "", {}, "x"],
    "yaml": ["yaml@2.8.0", "", {}, "x"],
    "@scope/ui": ["@scope/ui@2.1.0", "", { "optionalDependencies": { "semver": "^6" } }, "x"],
    "electron": ["electron@44.9.1", "", { "dependencies": { "@electron/get": "^5" } }, "x"],
    "@electron/get": ["@electron/get@5.0.0", "", { "dependencies": { "undici": "^7" } }, "x"],
    "undici": ["undici@7.30.0", "", {}, "x"],
    "builder": ["builder@26.0.0", "", { "dependencies": { "tar": "^7" } }, "x"],
    "tar": ["tar@7.5.22", "", {}, "x"],
  }
}
"""


def test_the_desktop_ships_its_dependencies_tree_and_electron_alone(tmp_path: Path) -> None:
    (tmp_path / "bun.lock").write_text(LOCK)

    shipped = {(p.name, p.version) for p in desktop_packages(tmp_path)}

    assert shipped == {
        ("updater", "1.2.0"),
        ("semver", "7.7.3"),
        ("yaml", "2.8.0"),
        ("@scope/ui", "2.1.0"),
        ("semver", "6.3.1"),
        ("electron", "44.9.1"),
    }


def record(id_: str, severity: str, fixed: str) -> Record:
    return {
        "id": id_,
        "summary": f"{id_} summary",
        "database_specific": {"severity": severity},
        "affected": [{"package": {"name": "pypdf"}, "ranges": [{"events": [{"fixed": fixed}]}]}],
    }


RECORDS: dict[str, Record] = {
    "PYSEC-1": {"id": "PYSEC-1", "aliases": ["GHSA-high"], "affected": []},
    "GHSA-high": record("GHSA-high", "HIGH", "6.21.4"),
    "GHSA-crit": record("GHSA-crit", "CRITICAL", "6.21.2"),
    "GHSA-mod": record("GHSA-mod", "MODERATE", "6.20.1"),
}
PYPDF = Package("engine", "PyPI", "pypdf", "6.20.0")
IDS = {PYPDF: ["PYSEC-1", "GHSA-high", "GHSA-crit", "GHSA-mod"]}


def test_each_high_or_critical_advisory_fails_once_under_its_github_id() -> None:
    failing = findings([PYPDF], IDS, RECORDS.__getitem__)

    assert report(failing) == [
        "engine: pypdf 6.20.0: critical GHSA-crit, fixed in 6.21.2: GHSA-crit summary",
        "engine: pypdf 6.20.0: high GHSA-high, fixed in 6.21.4: GHSA-high summary",
    ]


def test_an_accepted_advisory_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_advisories, "ACCEPTED", {"GHSA-crit": "no release fixes it yet"})

    failing = findings([PYPDF], IDS, RECORDS.__getitem__)

    assert [advisory.id for _, advisory in failing] == ["GHSA-high"]


def test_the_cloud_computers_npm_tools_ship_from_their_lockfiles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked_up: list[Package] = []
    monkeypatch.setattr(check_advisories, "python_packages", lambda part, project: [])
    monkeypatch.setattr(
        check_advisories, "advisory_ids", lambda packages: looked_up.extend(packages) or {}
    )

    check_advisories.main()

    lock = check_advisories.ROOT / "cloud_computer/coding_agent/package-lock.json"
    opencode = json.loads(lock.read_text())["packages"]["node_modules/@opencode/cli"]["version"]
    shipped = {(p.part, p.name, p.version) for p in looked_up}
    assert ("coding agent", "@opencode/cli", opencode) in shipped
    assert ("coding agent", "@opencode/cli-darwin-arm64", opencode) in shipped
    assert {"run code", "claude code", "codex"} <= {p.part for p in looked_up}
