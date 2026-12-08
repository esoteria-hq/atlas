"""No package Atlas ships has a known high or critical advisory (CASA's ASVS 6.1, keep components
up to date): Google's lab scan of the app finds these, and each one it finds costs a fix-and-recheck
round of the restricted-scope verification.

python3 scripts/check_advisories.py           when the change touches a dependency file
python3 scripts/check_advisories.py --always  every time (.github/workflows/advisories.yml, daily)

A change is measured from its base as scripts/check_changes.py measures it. A PR or merge that
touches no dependency file looks nothing up, so neither an osv.dev outage nor an advisory published
that day stops it; the daily run on main fails on those instead.

What ships: the engine's packages from uv.lock with every extra but no dev group (the Mac installs
`--extra claude`), the cloud computer's from cloud_computer/uv.lock the same way, its npm tools
(OpenCode, which the Mac runs too, the browser_run_code worker, Claude Code and Codex) from their
package-lock.json files, and the desktop app's: the tree of its `dependencies` in bun.lock, and
Electron itself. The build tools (`devDependencies` but Electron) never reach a user and are left
out. Each package's version is
looked up in OSV (osv.dev), and an advisory fails the check when GitHub's advisory database rates
it high or critical, when any of its CVSS v3 or v4 vectors has a base score of 7.0 or more
(scripts/cvss_scores.py), or when it reports a malicious package (OSV's MAL- records), unless
ACCEPTED names it.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from time import sleep
from typing import Any, NotRequired, TypedDict

from check_changed import changed_files
from check_changes import Repo
from cvss_scores import base_score

ROOT = Path(__file__).resolve().parent.parent
OSV = "https://api.osv.dev/v1"
RANKS = ("UNRATED", "LOW", "MODERATE", "HIGH", "CRITICAL", "MALICIOUS")
FAILING = ("HIGH", "CRITICAL", "MALICIOUS")
# An advisory no release fixes yet, by its GHSA id, with why it can wait until one does.
ACCEPTED: dict[str, str] = {}
# The cloud computer's npm tools, each pinned by its folder's package-lock.json. The Mac downloads
# OpenCode from the coding agent's lockfile too (desktop/src/main/coding-jobs/opencode-install.ts).
NPM_TOOLS = {
    "coding agent": "coding_agent",
    "run code": "run_code",
    "claude code": "claude_code",
    "codex": "codex",
}
# The files that say what ships, and this check's own: a change to one is looked up before it
# merges. Any other change merges whatever osv.dev says; the daily run on main catches new ones.
DEPENDENCY_FILES = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        "cloud_computer/pyproject.toml",
        "cloud_computer/uv.lock",
        "desktop/package.json",
        "desktop/bun.lock",
        *(
            f"cloud_computer/{folder}/{name}"
            for folder in NPM_TOOLS.values()
            for name in ("package.json", "package-lock.json")
        ),
        "scripts/check_advisories.py",
        "scripts/cvss_scores.py",
    }
)
# The waits before each try after the first: a dropped connection or a blip at osv.dev passes.
RETRY_WAITS = (2.0, 5.0, 10.0)


@dataclass(frozen=True, order=True)
class Package:
    part: str
    ecosystem: str
    name: str
    version: str


class Event(TypedDict, total=False):
    fixed: str


class Range(TypedDict, total=False):
    events: list[Event]


class Affected(TypedDict, total=False):
    package: dict[str, str]
    ranges: list[Range]


class Record(TypedDict):
    """An OSV advisory, the fields this check reads."""

    id: str
    aliases: NotRequired[list[str]]
    summary: NotRequired[str]
    database_specific: NotRequired[dict[str, Any]]
    # Its CVSS vectors: {"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/..."}.
    severity: NotRequired[list[dict[str, str]]]
    affected: NotRequired[list[Affected]]


class Locked(TypedDict, total=False):
    """A bun.lock package's needs."""

    dependencies: dict[str, str]
    optionalDependencies: dict[str, str]


@dataclass(frozen=True)
class Advisory:
    id: str
    severity: str
    # The highest base score of its CVSS vectors, when it has one this can score.
    score: float | None
    summary: str
    fixed: tuple[str, ...]


def python_packages(part: str, project: Path) -> list[Package]:
    exported = subprocess.run(
        ["uv", "export", "--frozen", "--no-dev", "--all-extras", "--no-emit-project"]
        + ["--no-hashes", "--no-header", "--no-annotate"],
        cwd=project,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pins = re.findall(r"^([A-Za-z0-9._-]+)==([^\s;]+)", exported, re.MULTILINE)
    return [Package(part, "PyPI", name, version) for name, version in pins]


def _names(key: str) -> list[str]:
    """A bun.lock key's package names: `@electron/get/semver` is `@electron/get` then `semver`."""
    segments = key.split("/")
    names: list[str] = []
    while segments:
        first = segments.pop(0)
        names.append(f"{first}/{segments.pop(0)}" if first.startswith("@") else first)
    return names


def desktop_packages(desktop: Path) -> list[Package]:
    # bun.lock is JSON with trailing commas.
    lock = json.loads(re.sub(r",(\s*[}\]])", r"\1", (desktop / "bun.lock").read_text()))
    locked: dict[str, list[Any]] = lock["packages"]
    workspace: dict[str, dict[str, str]] = lock["workspaces"][""]

    def resolve(parent: list[str], name: str) -> str | None:
        # Node's lookup: the copy nested under the parent, then under each folder above it.
        for depth in range(len(parent), -1, -1):
            key = "/".join([*parent[:depth], name])
            if key in locked:
                return key
        return None

    def version(key: str) -> tuple[str, str]:
        name, _, at = str(locked[key][0]).rpartition("@")
        return name, at

    seen: set[str] = set()
    waiting = [key for key in (resolve([], name) for name in workspace["dependencies"]) if key]
    while waiting:
        key = waiting.pop()
        if key in seen:
            continue
        seen.add(key)
        # A registry package's entry: its name@version, registry, needs and checksum.
        info: Locked = locked[key][2]
        needs = {**info.get("dependencies", {}), **info.get("optionalDependencies", {})}
        waiting += [found for name in needs if (found := resolve(_names(key), name))]
    # Electron is the app's runtime; its own dependencies only fetch it at install.
    seen.add("electron")
    return [Package("desktop", "npm", *version(key)) for key in seen]


def npm_packages(part: str, project: Path) -> list[Package]:
    """Every package a package-lock.json installs, each platform's build included: these install
    with `npm ci --omit=dev` (or from the lockfile's own addresses) and have no build tools."""
    locked: dict[str, dict[str, Any]] = json.loads((project / "package-lock.json").read_text())[
        "packages"
    ]
    return [
        Package(part, "npm", key.rpartition("node_modules/")[2], info["version"])
        for key, info in locked.items()
        if key and not info.get("dev")
    ]


class Unreachable(Exception):
    """osv.dev didn't answer, at any try."""


def _ask(request: urllib.request.Request | str) -> Any:
    """osv.dev's answer, tried again after each of RETRY_WAITS."""
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return json.load(answer)
        except (OSError, http.client.HTTPException, ValueError) as error:
            if wait is None:
                tries = len(RETRY_WAITS) + 1
                raise Unreachable(f"osv.dev unreachable after {tries} tries: {error}") from error
            sleep(wait)


def _post(url: str, body: object) -> dict[str, list[dict[str, list[dict[str, str]]]]]:
    return _ask(
        urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    )


def _get(url: str) -> Record:
    return _ask(url)


def advisory_ids(packages: list[Package]) -> dict[Package, list[str]]:
    """Each package's advisory ids, from OSV's batch query, 1000 queries a request."""
    found: dict[Package, list[str]] = {}
    for start in range(0, len(packages), 1000):
        batch = packages[start : start + 1000]
        queries = [
            {"package": {"ecosystem": p.ecosystem, "name": p.name}, "version": p.version}
            for p in batch
        ]
        results = _post(f"{OSV}/querybatch", {"queries": queries})["results"]
        for package, result in zip(batch, results, strict=True):
            if vulns := result.get("vulns"):
                found[package] = [vuln["id"] for vuln in vulns]
    return found


def advisory(record: Record, package: Package) -> Advisory:
    fixed = tuple(
        event["fixed"]
        for affected in record.get("affected", [])
        if affected.get("package", {}).get("name", "").lower() == package.name.lower()
        for range_ in affected.get("ranges", [])
        for event in range_.get("events", [])
        if "fixed" in event
    )
    scores = (base_score(entry.get("score", "")) for entry in record.get("severity", []))
    score = max((found for found in scores if found is not None), default=None)
    rated = str(record.get("database_specific", {}).get("severity", "UNRATED")).upper()
    if any(name.startswith("MAL-") for name in [record["id"], *record.get("aliases", [])]):
        severity = "MALICIOUS"
    else:
        severity = max(rated if rated in RANKS else "UNRATED", _rating(score), key=RANKS.index)
    return Advisory(record["id"], severity, score, record.get("summary", ""), fixed)


def _rating(score: float | None) -> str:
    """CVSS's own rating of a base score."""
    if score is None or score == 0:
        return "UNRATED"
    return (
        "CRITICAL" if score >= 9 else "HIGH" if score >= 7 else "MODERATE" if score >= 4 else "LOW"
    )


def findings(
    packages: list[Package],
    ids: dict[Package, list[str]],
    fetch: Callable[[str], Record],
) -> list[tuple[Package, Advisory]]:
    """The failing advisories ACCEPTED doesn't name. OSV gives an advisory under each database's
    id; GitHub's (GHSA) carries its rating, so each counts once, by its GHSA id. A malicious
    package's record (MAL-) counts by its own id."""
    wanted = sorted({id_ for package in packages for id_ in ids.get(package, [])})
    with ThreadPoolExecutor(max_workers=16) as pool:
        records = dict(zip(wanted, pool.map(fetch, wanted), strict=True))
    found: list[tuple[Package, Advisory]] = []
    for package in sorted(packages):
        ghsa = {
            id_
            if id_.startswith("MAL-")
            else next(
                (a for a in [id_, *records[id_].get("aliases", [])] if a.startswith("GHSA-")), id_
            )
            for id_ in ids.get(package, [])
        }
        for id_ in sorted(ghsa):
            record = records.get(id_) or fetch(id_)
            found.append((package, advisory(record, package)))
    return [
        (package, adv)
        for package, adv in found
        if adv.severity in FAILING and adv.id not in ACCEPTED
    ]


def report(failing: Iterable[tuple[Package, Advisory]]) -> list[str]:
    lines: list[str] = []
    for package, adv in failing:
        score = "" if adv.score is None else f" (CVSS {adv.score})"
        fixed = ", ".join(adv.fixed) or "no release yet"
        lines.append(
            f"{package.part}: {package.name} {package.version}: {adv.severity.lower()} {adv.id}"
            f"{score}, fixed in {fixed}: {adv.summary}"
        )
    return lines


def changed_dependency_files(root: Path) -> list[str] | None:
    """The dependency files the change touches, or None when it has no base to compare with."""
    repo = Repo(root)
    base = repo.base()
    if base is None:
        return None
    return [path for path in changed_files(repo, base) if path in DEPENDENCY_FILES]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The advisories in the packages Atlas ships.")
    parser.add_argument(
        "--always", action="store_true", help="look up even when no dependency file changed"
    )
    if not parser.parse_args(argv).always and changed_dependency_files(ROOT) == []:
        print(
            "check_advisories: no dependency file changed, so nothing is looked up; "
            "the daily run on main looks up every package (.github/workflows/advisories.yml)"
        )
        return 0
    packages = sorted(
        {
            *python_packages("engine", ROOT),
            *python_packages("cloud computer", ROOT / "cloud_computer"),
            *desktop_packages(ROOT / "desktop"),
            *(
                package
                for part, folder in NPM_TOOLS.items()
                for package in npm_packages(part, ROOT / "cloud_computer" / folder)
            ),
        }
    )
    try:
        lines = report(
            findings(packages, advisory_ids(packages), lambda id_: _get(f"{OSV}/vulns/{id_}"))
        )
    except Unreachable as error:
        print(f"check_advisories: {error}", file=sys.stderr)
        return 1
    if lines:
        print("\n".join(lines))
        print(
            f"check_advisories: {len(lines)} high or critical advisories in what Atlas ships. "
            "Upgrade each to a fixed release; one no release fixes yet goes in ACCEPTED with why.",
            file=sys.stderr,
        )
        return 1
    print(f"check_advisories: no high or critical advisory in {len(packages)} shipped packages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
