"""The advisory check reads what Atlas ships and fails on its high and critical advisories only."""

import io
import json
import subprocess
import urllib.error
import urllib.request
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


def test_a_malicious_package_record_fails_though_no_one_rated_it() -> None:
    package = Package("desktop", "npm", "left-pad-js", "1.0.0")
    malicious: Record = {
        "id": "MAL-2026-1",
        "summary": "Malicious code in left-pad-js (npm)",
        "affected": [{"package": {"name": "left-pad-js"}}],
    }

    failing = findings([package], {package: ["MAL-2026-1"]}, {"MAL-2026-1": malicious}.__getitem__)

    assert report(failing) == [
        "desktop: left-pad-js 1.0.0: malicious MAL-2026-1, fixed in no release yet: "
        "Malicious code in left-pad-js (npm)"
    ]


def scored(id_: str, vector: str, severity: str | None = None) -> Record:
    found: Record = {"id": id_, "summary": f"{id_} summary"}
    found["severity"] = [{"type": f"CVSS_V{vector[5]}", "score": vector}]
    if severity:
        found["database_specific"] = {"severity": severity}
    return found


def test_a_cvss_score_of_7_or_more_fails_whatever_github_rated_it() -> None:
    records = {
        "GHSA-moderate-but-7-5": scored(
            "GHSA-moderate-but-7-5", "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", "MODERATE"
        ),
        "PYSEC-unrated-v4-7-1": scored(
            "PYSEC-unrated-v4-7-1",
            "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:P/VC:H/VI:N/VA:N/SC:N/SI:N/SA:N",
        ),
        "GHSA-moderate-6-4": scored(
            "GHSA-moderate-6-4", "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:C/C:L/I:L/A:N", "MODERATE"
        ),
    }

    failing = findings([PYPDF], {PYPDF: [*records]}, records.__getitem__)

    assert [(advisory.id, advisory.severity) for _, advisory in failing] == [
        ("GHSA-moderate-but-7-5", "HIGH"),
        ("PYSEC-unrated-v4-7-1", "HIGH"),
    ]
    assert report(failing)[0] == (
        "engine: pypdf 6.20.0: high GHSA-moderate-but-7-5 (CVSS 7.5), "
        "fixed in no release yet: GHSA-moderate-but-7-5 summary"
    )


def test_the_cloud_computers_npm_tools_ship_from_their_lockfiles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    looked_up: list[Package] = []

    def no_python(part: str, project: Path) -> list[Package]:
        return []

    def look_up(packages: list[Package]) -> dict[Package, list[str]]:
        looked_up.extend(packages)
        return {}

    monkeypatch.setattr(check_advisories, "python_packages", no_python)
    monkeypatch.setattr(check_advisories, "advisory_ids", look_up)

    check_advisories.main(["--always"])

    lock = check_advisories.ROOT / "cloud_computer/coding_agent/package-lock.json"
    opencode = json.loads(lock.read_text())["packages"]["node_modules/@opencode/cli"]["version"]
    shipped = {(p.part, p.name, p.version) for p in looked_up}
    assert ("coding agent", "@opencode/cli", opencode) in shipped
    assert ("coding agent", "@opencode/cli-darwin-arm64", opencode) in shipped
    assert {"run code", "claude code", "codex"} <= {p.part for p in looked_up}


class Osv:
    """osv.dev as the check reaches it: each request fails while failures last, then answers."""

    def __init__(self, failures: int, answer: object) -> None:
        self.failures = failures
        self.answer = answer
        self.requests = 0
        self.waits: list[float] = []

    def urlopen(self, request: object, timeout: float) -> io.BytesIO:
        self.requests += 1
        if self.requests <= self.failures:
            raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        return io.BytesIO(json.dumps(self.answer).encode())


def reach(monkeypatch: pytest.MonkeyPatch, osv: Osv) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", osv.urlopen)
    monkeypatch.setattr(check_advisories, "sleep", osv.waits.append)


def one_package(monkeypatch: pytest.MonkeyPatch, changed: list[str] | None) -> None:
    def engine_only(part: str, project: Path) -> list[Package]:
        return [PYPDF] if part == "engine" else []

    def nothing(part: str, project: Path) -> list[Package]:
        return []

    def no_desktop(desktop: Path) -> list[Package]:
        return []

    def changed_files(root: Path) -> list[str] | None:
        return changed

    monkeypatch.setattr(check_advisories, "python_packages", engine_only)
    monkeypatch.setattr(check_advisories, "npm_packages", nothing)
    monkeypatch.setattr(check_advisories, "desktop_packages", no_desktop)
    monkeypatch.setattr(check_advisories, "changed_dependency_files", changed_files)


NO_ADVISORY: dict[str, list[dict[str, list[str]]]] = {"results": [{}]}


def test_a_dropped_connection_to_osv_is_tried_again(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    osv = Osv(failures=2, answer=NO_ADVISORY)
    reach(monkeypatch, osv)
    one_package(monkeypatch, ["uv.lock"])

    assert check_advisories.main([]) == 0

    assert osv.requests == 3
    assert osv.waits == [2.0, 5.0]
    assert "no high or critical advisory in 1 shipped packages" in capsys.readouterr().out


def test_osv_unreachable_fails_a_dependency_change_saying_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    osv = Osv(failures=99, answer={})
    reach(monkeypatch, osv)
    one_package(monkeypatch, ["uv.lock"])

    assert check_advisories.main([]) == 1

    said = capsys.readouterr().err
    assert osv.requests == 4
    assert said.startswith("check_advisories: osv.dev unreachable after 4 tries: ")
    assert "Connection refused" in said
    assert "Traceback" not in said


def test_a_change_to_no_dependency_file_looks_nothing_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    osv = Osv(failures=99, answer={})
    reach(monkeypatch, osv)
    one_package(monkeypatch, [])

    assert check_advisories.main([]) == 0

    assert osv.requests == 0
    assert "no dependency file changed" in capsys.readouterr().out


def test_always_looks_up_without_a_dependency_change(monkeypatch: pytest.MonkeyPatch) -> None:
    osv = Osv(failures=99, answer={})
    reach(monkeypatch, osv)
    one_package(monkeypatch, [])

    assert check_advisories.main(["--always"]) == 1

    assert osv.requests == 4


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.mark.parametrize(
    ("path", "changed"),
    [
        ("cloud_computer/coding_agent/package-lock.json", True),
        ("desktop/bun.lock", True),
        ("pyproject.toml", True),
        ("scripts/check_advisories.py", True),
        ("README.md", False),
        ("desktop/src/app.ts", False),
    ],
)
def test_a_change_counts_when_it_touches_a_dependency_file(
    tmp_path: Path, path: str, changed: bool
) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    git(
        tmp_path,
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@x",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "base",
    )
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text("changed\n")

    assert check_advisories.changed_dependency_files(tmp_path) == ([path] if changed else [])
