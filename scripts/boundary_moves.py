"""A change that loosens an enforced boundary records why in an ADR (CODING_STANDARDS.md,
Definition of done item 6): one that lets an existing engine module import more (a layer moved
or joined, a forbidden module dropped, an import ignored, a contract deleted) in `pyproject.toml`'s
`[tool.importlinter]`, exempts a file from a ruff rule (`[tool.ruff.lint.per-file-ignores]`), or
lets more tasks start with no owner (`scripts/check_background_tasks.py`'s `EXCEPTIONS`). It
passes when the change adds a file in `docs/adr/`, or names one that is there on a line it adds
to the file it changed. A new module taking its place, a boundary drawn tighter, and a contract
reworded or renamed pass without one.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Callable
from itertools import permutations
from pathlib import Path
from typing import Any, cast

PYPROJECT = "pyproject.toml"
TASKS = "scripts/check_background_tasks.py"
ADRS = "docs/adr/"
FIX = (
    "moves an enforced boundary: record why in a new docs/adr/ file, or name the ADR that covers "
    "it on a line this change adds here (CODING_STANDARDS.md, Definition of done item 6)"
)
_ADR = re.compile(r"docs/adr/[\w.-]*\w")
_MODULE = re.compile(r"\batlas\.(\w+)")
# A contract's words, which bound nothing.
_WORDS = {"name", "broken_contract_guidance"}
# The lists a contract loosens by adding to; it loosens every other list by taking away.
_LOOSER_WHEN_GROWN = {"ignore_imports", "exhaustive_ignores", "allowed_modules"}
# The switches a contract loosens by turning on, and those it loosens by turning off.
_LOOSER_ON = {"allow_indirect_imports"}
_LOOSER_OFF = {"exhaustive"}

type Contract = dict[str, Any]


def problems(
    root: Path,
    old_text: Callable[[str], str],
    changed: set[str],
    added: dict[str, list[tuple[int, str]]],
    adrs: frozenset[str],
) -> list[str]:
    """Each file whose change loosens a boundary and names no ADR."""
    new_adr = any(path.startswith(ADRS) and path not in adrs for path in added)
    found: list[tuple[str, str]] = []
    # A file the base doesn't hold yet moves nothing.
    if PYPROJECT in changed and (was := old_text(PYPROJECT)):
        old, new = _toml(was), _toml(_read(root / PYPROJECT))
        if loosened := _contracts_loosened(old, new):
            found.append((PYPROJECT, f"the engine's import contracts ({', '.join(loosened)})"))
        if exempted := _ruff_exemptions(old, new):
            found.append((PYPROJECT, f"ruff's per-file-ignores ({', '.join(exempted)})"))
    tasks_were = old_text(TASKS) if TASKS in changed else ""
    if tasks_were and _ownerless(_read(root / TASKS)) > _ownerless(tasks_were):
        found.append((TASKS, "the tasks started with no owner (EXCEPTIONS)"))
    return [
        f"{path}:1: {what} {FIX}"
        for path, what in found
        if not new_adr and not _names_an_adr(root, added.get(path, []))
    ]


def _names_an_adr(root: Path, lines: list[tuple[int, str]]) -> bool:
    return any((root / adr).is_file() for _, text in lines for adr in _ADR.findall(text))


def _read(file: Path) -> str:
    return file.read_text() if file.is_file() else ""


def _toml(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def _contracts(config: dict[str, Any]) -> list[Contract]:
    return config.get("tool", {}).get("importlinter", {}).get("contracts", [])


def _layer_modules(contracts: list[Contract]) -> set[str]:
    return {
        module
        for contract in contracts
        for layer in contract.get("layers", [])
        for module in _layer(layer)[0]
    }


def _layer(layer: str) -> tuple[list[str], bool]:
    """A layer's modules, and whether they are independent (`|`) rather than free to import each
    other (`:`)."""
    independent = "|" in layer
    return [part.strip() for part in layer.split("|" if independent else ":")], independent


def _contracts_loosened(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """The names of the contracts the change loosens for modules that were there before."""
    before, after = _contracts(old), _contracts(new)
    there = _layer_modules(before)

    def about_old(entry: object) -> bool:
        return not isinstance(entry, str) or set(_MODULE.findall(entry)) <= there

    def kept(value: object) -> object:
        entries = sorted(filter(about_old, _entries(value)))
        return entries if isinstance(value, list) else value

    def bounds(contract: Contract) -> Contract:
        return {
            key: kept(value)
            for key, value in contract.items()
            if key not in _WORDS and key != "layers"
        } | {"layers": sorted(_may_import(contract, there))}

    by_name = {contract.get("name"): contract for contract in after}
    loosened: list[str] = []
    for contract in before:
        now = by_name.get(contract.get("name"))
        if now is None:
            # Renamed, its bounds unchanged, or else deleted.
            if not any(bounds(other) == bounds(contract) for other in after):
                loosened.append(str(contract.get("name")))
        elif _looser(bounds(contract), bounds(now)):
            loosened.append(str(contract.get("name")))
    return sorted(set(loosened))


def _may_import(contract: Contract, there: set[str]) -> set[tuple[str, str]]:
    """Each pair of modules that were there before where the first may import the second under a
    layers contract: one in a higher layer, or a sibling joined by `:`."""
    place: dict[str, tuple[int, bool]] = {}
    for index, layer in enumerate(contract.get("layers", [])):
        modules, independent = _layer(layer)
        place |= {module: (index, independent) for module in modules if module in there}
    return {
        (upper, lower)
        for upper, lower in permutations(place, 2)
        if place[upper][0] < place[lower][0]
        or (place[upper][0] == place[lower][0] and not place[upper][1])
    }


def _entries(value: object) -> set[str]:
    """A contract's list, as text; nothing for any other value."""
    return (
        {str(entry) for entry in cast("list[object]", value)} if isinstance(value, list) else set()
    )


def _looser(old: Contract, new: Contract) -> bool:
    """Whether a contract's bounds `new` let a module import what `old` didn't."""
    for key in old.keys() | new.keys():
        was, now = old.get(key), new.get(key)
        gained, lost = _entries(now) - _entries(was), _entries(was) - _entries(now)
        if was == now:
            continue
        if key == "layers" or key in _LOOSER_WHEN_GROWN:
            looser = bool(gained)
        elif isinstance(was, list) or isinstance(now, list):
            looser = bool(lost)
        elif key in _LOOSER_ON:
            looser = bool(now)
        elif key in _LOOSER_OFF:
            looser = not now
        else:
            looser = True
        if looser:
            return True
    return False


def _ruff_exemptions(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """The files the change exempts from a ruff rule they weren't exempt from."""

    def ignores(config: dict[str, Any]) -> dict[str, list[str]]:
        lint = config.get("tool", {}).get("ruff", {}).get("lint", {})
        return cast("dict[str, list[str]]", lint.get("per-file-ignores", {}))

    was = ignores(old)
    return sorted(
        pattern for pattern, codes in ignores(new).items() if set(codes) - set(was.get(pattern, []))
    )


def _ownerless(source: str) -> int:
    """How many tasks `EXCEPTIONS` lets start with no owner, all told."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0
    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            named, value = node.target, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            named, value = node.targets[0], node.value
        else:
            continue
        if isinstance(named, ast.Name) and named.id == "EXCEPTIONS" and isinstance(value, ast.Dict):
            return sum(map(_count, value.values))
    return 0


def _count(exception: ast.expr) -> int:
    """The count an `EXCEPTIONS` entry gives: `(2, why)`."""
    if isinstance(exception, ast.Tuple) and exception.elts:
        first = exception.elts[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, int):
            return first.value
    return 0
