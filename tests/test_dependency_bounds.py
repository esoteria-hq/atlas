"""Every dependency of the engine carries an upper bound (`>=floor,<next_major`), so a new major
release arrives only when someone raises the bound: add one with `uv add`, then bound it."""

import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
# A version clause that stops at some release: below one, at most one, or exactly one.
_UPPER = re.compile(r"(?:<|<=|==|~=)\s*[\w.*+!-]+")


def unbounded(requirements: list[str]) -> list[str]:
    """The requirements whose version clauses name no upper bound."""
    return [each for each in requirements if not _UPPER.search(each.split(";", 1)[0])]


def _requirements() -> list[str]:
    """The project's dependencies, its optional ones and its dependency groups'."""
    pyproject = tomllib.loads(PYPROJECT.read_text())
    project = pyproject["project"]
    groups = [
        *project.get("optional-dependencies", {}).values(),
        *pyproject.get("dependency-groups", {}).values(),
    ]
    listed = [*project["dependencies"]]
    listed += [each for group in groups for each in group if isinstance(each, str)]
    return listed


def test_every_dependency_has_an_upper_bound() -> None:
    assert unbounded(_requirements()) == [], (
        "bound each below its next major release in pyproject.toml (`>=floor,<next_major`)"
    )


def test_a_floor_alone_or_no_version_is_unbounded() -> None:
    assert unbounded(["httpx>=0.28", "pyyaml", "openpyxl>=3.1; python_version>'3'"]) == [
        "httpx>=0.28",
        "pyyaml",
        "openpyxl>=3.1; python_version>'3'",
    ]
    assert unbounded(["httpx>=0.28,<1", "regex>=2026.9.29,<2027", "ruff==0.16.10"]) == []
