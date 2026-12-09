"""A change that loosens an enforced boundary records why in an ADR: one that lets an existing
engine or cloud-computer module import more (a layer moved or joined, a forbidden module dropped,
an import ignored, a contract deleted) in `pyproject.toml` or `cloud_computer/pyproject.toml`'s
`[tool.importlinter]`, exempts a file from a ruff rule (`[tool.ruff.lint.per-file-ignores]`), lets
more tasks start with no owner (`scripts/check_background_tasks.py`'s `EXCEPTIONS`), disables a
desktop lint rule (`desktop/lint/left-off.mjs`'s `LEFT_OFF`), or adds a polling exemption
(`desktop/lint/config.mjs`'s `READS_AGAIN`). Each loosening passes when the change names an ADR
that is there on a line it adds within that setting (the contract's table, the entry, or the
comment lines right above it), or adds a file in `docs/adr/` that names the contract, rule, or
file. A new module taking its place, a boundary drawn tighter, and a contract reworded or renamed
pass without one.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections.abc import Callable
from itertools import permutations
from pathlib import Path
from typing import Any, NamedTuple, cast

PYPROJECT = "pyproject.toml"
CLOUD_PYPROJECT = "cloud_computer/pyproject.toml"
TASKS = "scripts/check_background_tasks.py"
DESKTOP_LEFT_OFF = "desktop/lint/left-off.mjs"
DESKTOP_LINT_CONFIG = "desktop/lint/config.mjs"
DESKTOP_OXLINTRC = "desktop/.oxlintrc.json"
ADRS = "docs/adr/"
FIX = (
    "moves an enforced boundary: name the ADR that covers each on a line this change adds within "
    "it, or add a docs/adr/ file that names it"
)
_ADR = re.compile(r"docs/adr/[\w.-]*\w")
_TABLE = re.compile(r"\s*(\[\[?[\w.\-\"' ]+\]\]?)\s*(#.*)?")
_KEY = re.compile(r"""\s*("(?:[^"\\]|\\.)*"|'[^']*'|[\w-]+)\s*=""")
_JS_KEY = re.compile(r"""^\s{2}"([^"]+)":""")
_CONTRACT = "[[tool.importlinter.contracts]]"
_RUFF_IGNORES = "[tool.ruff.lint.per-file-ignores]"
# A contract's words, which bound nothing.
_WORDS = {"name", "broken_contract_guidance"}
# The lists a contract loosens by adding to; it loosens every other list by taking away.
_LOOSER_WHEN_GROWN = {"ignore_imports", "exhaustive_ignores", "allowed_modules"}
# The switches a contract loosens by turning on, and those it loosens by turning off.
_LOOSER_ON = {"allow_indirect_imports"}
_LOOSER_OFF = {"exhaustive"}

type Contract = dict[str, Any]


class Loosening(NamedTuple):
    """One setting a change loosens: the file and kind it is in, what an ADR names to cover it (a
    contract's name, a file), and its lines in the changed file (none once it is deleted)."""

    path: str
    kind: str
    name: str
    lines: range


def problems(
    root: Path,
    old_text: Callable[[str], str],
    changed: set[str],
    added: dict[str, list[tuple[int, str]]],
    adrs: frozenset[str],
) -> list[str]:
    """Each kind of boundary the change loosens with no ADR, naming the settings."""
    new_adrs = _plain(
        " ".join(
            text
            for path, lines in added.items()
            if path.startswith(ADRS) and path not in adrs
            for _, text in lines
        )
    )
    found: list[Loosening] = []
    # A file the base doesn't hold yet moves nothing.
    for pyproject, label in (
        (PYPROJECT, "the engine's import contracts"),
        (CLOUD_PYPROJECT, "the cloud computer's import contracts"),
    ):
        if pyproject in changed and (was := old_text(pyproject)):
            text = _read(root / pyproject)
            old, new = _toml(was), _toml(text)
            tables = _tables(text.splitlines())
            found += _contracts_loosened(pyproject, label, old, new, tables)
            found += _ruff_exemptions(pyproject, old, new, text.splitlines(), tables)
    tasks_were = old_text(TASKS) if TASKS in changed else ""
    if tasks_were:
        found += _ownerless_added(tasks_were, _read(root / TASKS))
    for js_path, const_name, kind in (
        (DESKTOP_LEFT_OFF, "LEFT_OFF", "the desktop's left-off lint rules"),
        (DESKTOP_LINT_CONFIG, "READS_AGAIN", "the desktop's READS_AGAIN polling exemptions"),
    ):
        if js_path in changed and (was := old_text(js_path)):
            found += _js_object_keys_added(js_path, kind, const_name, was, _read(root / js_path))
    if DESKTOP_OXLINTRC in changed and (was := old_text(DESKTOP_OXLINTRC)):
        found += _desktop_import_boundaries_loosened(was, _read(root / DESKTOP_OXLINTRC))
    bare: dict[tuple[str, str], list[str]] = {}
    for loosening in found:
        lines = [(n, text) for n, text in added.get(loosening.path, []) if n in loosening.lines]
        if _plain(loosening.name) not in new_adrs and not _names_an_adr(root, lines):
            names = bare.setdefault((loosening.path, loosening.kind), [])
            names += [loosening.name] if loosening.name not in names else []
    return [f"{path}:1: {kind} ({', '.join(names)}) {FIX}" for (path, kind), names in bare.items()]


def _names_an_adr(root: Path, lines: list[tuple[int, str]]) -> bool:
    return any((root / adr).is_file() for _, text in lines for adr in _ADR.findall(text))


def _plain(text: str) -> str:
    return " ".join(text.lower().split())


def _owned(lines: list[str], start: int, prefix: str = "#") -> int:
    """The first of the comment lines right above line `start`, which belong to it, or `start`."""
    while start > 1 and lines[start - 2].lstrip().startswith(prefix):
        start -= 1
    return start


def _spans(lines: list[str], starts: list[int], end: int, prefix: str = "#") -> list[range]:
    """Each entry from its line in `starts`, with the comments above it, up to the next or `end`."""
    owned = [_owned(lines, start, prefix) for start in starts] + [end]
    return [range(first, after) for first, after in zip(owned, owned[1:], strict=False)]


def _tables(lines: list[str]) -> list[tuple[str, range]]:
    """Each TOML table's header and its lines."""
    headers = [
        (n, match[1]) for n, line in enumerate(lines, 1) if (match := _TABLE.fullmatch(line))
    ]
    spans = _spans(lines, [n for n, _ in headers], len(lines) + 1)
    return [(header, span) for (_, header), span in zip(headers, spans, strict=True)]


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


def _contracts_loosened(
    path: str,
    kind: str,
    old: dict[str, Any],
    new: dict[str, Any],
    tables: list[tuple[str, range]],
) -> list[Loosening]:
    """The contracts the change loosens for modules that were there before."""
    before, after = _contracts(old), _contracts(new)
    root_package = str(old.get("tool", {}).get("importlinter", {}).get("root_package", "atlas"))
    module_re = re.compile(rf"\b{re.escape(root_package)}\.(\w+)")
    there = _layer_modules(before)

    def about_old(entry: object) -> bool:
        return not there or not isinstance(entry, str) or set(module_re.findall(entry)) <= there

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
    spans = [span for header, span in tables if header == _CONTRACT]
    # Contracts written other than as their own tables have no lines to name an ADR on.
    where = dict(zip((contract.get("name") for contract in after), spans, strict=False))
    return [
        Loosening(path, kind, name, where.get(name, range(0))) for name in sorted(set(loosened))
    ]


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


def _ruff_exemptions(
    path: str,
    old: dict[str, Any],
    new: dict[str, Any],
    lines: list[str],
    tables: list[tuple[str, range]],
) -> list[Loosening]:
    """The files the change exempts from a ruff rule they weren't exempt from."""

    def ignores(config: dict[str, Any]) -> dict[str, list[str]]:
        lint = config.get("tool", {}).get("ruff", {}).get("lint", {})
        return cast("dict[str, list[str]]", lint.get("per-file-ignores", {}))

    entries: dict[str, range] = {}
    for header, table in tables:
        if header == _RUFF_IGNORES:
            keys = [(n, match[1]) for n in table[1:] if (match := _KEY.match(lines[n - 1]))]
            spans = _spans(lines, [n for n, _ in keys], table.stop)
            entries |= {
                next(iter(_toml(f"{key} = 0")), key): span
                for (_, key), span in zip(keys, spans, strict=True)
            }
    was = ignores(old)
    return [
        Loosening(path, "ruff's per-file-ignores", pattern, entries.get(pattern, range(0)))
        for pattern, codes in sorted(ignores(new).items())
        if set(codes) - set(was.get(pattern, []))
    ]


def _js_object_keys(source: str, const_name: str) -> dict[str, range]:
    """Top-level string keys of a formatted JS object literal `const <name> = { ... };`,
    with each key's line range including leading `//` comments."""
    lines = source.splitlines()
    start_re = re.compile(rf"^(?:export\s+)?const\s+{re.escape(const_name)}\s*=\s*\{{")
    start_line = next((n for n, line in enumerate(lines, 1) if start_re.match(line)), None)
    if start_line is None:
        return {}
    end_line = next(
        (n for n in range(start_line + 1, len(lines) + 1) if lines[n - 1].startswith("};")),
        len(lines) + 1,
    )
    keys = [
        (n, match[1])
        for n in range(start_line + 1, end_line)
        if (match := _JS_KEY.match(lines[n - 1]))
    ]
    spans = _spans(lines, [n for n, _ in keys], end_line, prefix="//")
    return {key: span for (_, key), span in zip(keys, spans, strict=True)}


def _js_object_keys_added(
    path: str, kind: str, const_name: str, was: str, now: str
) -> list[Loosening]:
    """Each key added to a formatted JS exemption object literal."""
    before = _js_object_keys(was, const_name)
    after = _js_object_keys(now, const_name)
    return [Loosening(path, kind, key, after[key]) for key in sorted(after.keys() - before.keys())]


def _oxlint_import_restrictions(text: str) -> dict[str, dict[str, bool]]:
    """Map each file glob in `.oxlintrc.json`'s `no-restricted-imports` overrides to its banned
    target tokens (`target -> allow_type_imports`, False being stricter than True)."""
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
    try:
        parsed: object = json.loads(body)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    overrides: object = cast(dict[str, object], parsed).get("overrides", [])
    if not isinstance(overrides, list):
        return {}
    by_glob: dict[str, dict[str, bool]] = {}
    for entry in cast(list[object], overrides):
        if not isinstance(entry, dict):
            continue
        item = cast(dict[str, object], entry)
        rules: object = item.get("rules")
        files: object = item.get("files")
        if not isinstance(rules, dict) or not isinstance(files, list):
            continue
        rule: object = cast(dict[str, object], rules).get("no-restricted-imports")
        if rule is None:
            continue
        tokens = _restriction_tokens(rule)
        for glob in cast(list[object], files):
            if isinstance(glob, str):
                by_glob[glob] = tokens
    return by_glob


def _restriction_tokens(rule: object) -> dict[str, bool]:
    tokens: dict[str, bool] = {}
    if not isinstance(rule, list) or len(cast(list[object], rule)) < 2:
        return tokens
    config: object = cast(list[object], rule)[1]
    if not isinstance(config, dict):
        return tokens
    cfg = cast(dict[str, object], config)
    for path_item in (
        cast(list[object], cfg.get("paths", [])) if isinstance(cfg.get("paths"), list) else []
    ):
        if isinstance(path_item, str):
            tokens[f"path:{path_item}"] = False
        elif isinstance(path_item, dict):
            p = cast(dict[str, object], path_item)
            name = str(p.get("name", ""))
            names = p.get("importNames")
            if isinstance(names, list):
                for imp in cast(list[object], names):
                    tokens[f"path:{name}:{imp}"] = False
            else:
                tokens[f"path:{name}"] = False
    for pat_item in (
        cast(list[object], cfg.get("patterns", [])) if isinstance(cfg.get("patterns"), list) else []
    ):
        if not isinstance(pat_item, dict):
            continue
        p = cast(dict[str, object], pat_item)
        allow_types = bool(p.get("allowTypeImports", False))
        if isinstance(p.get("regex"), str):
            key = f"regex:{p['regex']}"
            tokens[key] = tokens.get(key, True) and allow_types
        if isinstance(p.get("group"), list):
            for grp in cast(list[object], p["group"]):
                key = f"group:{grp}"
                tokens[key] = tokens.get(key, True) and allow_types
    return tokens


def _desktop_import_boundaries_loosened(was: str, now: str) -> list[Loosening]:
    """Flag any `no-restricted-imports` glob in `desktop/.oxlintrc.json` that dropped or weakened
    a restriction."""
    before = _oxlint_import_restrictions(was)
    after = _oxlint_import_restrictions(now)
    found: list[Loosening] = []
    for glob, old_tokens in sorted(before.items()):
        if not old_tokens:
            continue
        new_tokens = after.get(glob, {})
        weakened = any(
            token not in new_tokens or (not old_allow and new_tokens[token])
            for token, old_allow in old_tokens.items()
        )
        if weakened:
            found.append(
                Loosening(
                    DESKTOP_OXLINTRC,
                    "the desktop's no-restricted-imports boundaries",
                    glob,
                    range(0),
                )
            )
    return found


def _ownerless_added(was: str, now: str) -> list[Loosening]:
    """When `EXCEPTIONS` lets more tasks start with no owner all told, each entry that lets more."""
    before, after = _exceptions(was), _exceptions(now)
    if sum(count for count, _, _ in after.values()) <= sum(c for c, _, _ in before.values()):
        return []
    return [
        Loosening(TASKS, "the tasks started with no owner in EXCEPTIONS", file, span)
        for key, (count, file, span) in after.items()
        if count > before.get(key, (0, "", range(0)))[0]
    ]


def _exceptions(source: str) -> dict[str, tuple[int, str, range]]:
    """`EXCEPTIONS`'s entries, as written: how many tasks each lets start with no owner, the file
    it names, and its lines with the comments above it."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    lines = source.splitlines()
    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            named, value = node.target, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            named, value = node.targets[0], node.value
        else:
            continue
        if isinstance(named, ast.Name) and named.id == "EXCEPTIONS" and isinstance(value, ast.Dict):
            return {
                ast.unparse(key): (
                    _count(exception),
                    _file(key),
                    range(_owned(lines, key.lineno), (exception.end_lineno or key.lineno) + 1),
                )
                for key, exception in zip(value.keys, value.values, strict=True)
                if key is not None
            }
    return {}


def _file(key: ast.expr) -> str:
    """The file an `EXCEPTIONS` key names: `("atlas/a.py", "go")`."""
    if isinstance(key, ast.Tuple) and key.elts:
        first = key.elts[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return ast.unparse(key)


def _count(exception: ast.expr) -> int:
    """The count an `EXCEPTIONS` entry gives: `(2, why)`."""
    if isinstance(exception, ast.Tuple) and exception.elts:
        first = exception.elts[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, int):
            return first.value
    return 0
