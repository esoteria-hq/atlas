"""Every wait a task can wait on is declared once (`atlas.store.waits`), with its kind and what it
means for the user, and every wait the code writes or names is one of them; a reader asks a kind
or a named group there rather than listing waits. The column takes no
CHECK: older releases wrote waits no longer written (`try_again`), which a profile may still hold
(.scratch/state-machines/issues/16-wake-ups-and-waits.md)."""

import ast
import re
import textwrap
from pathlib import Path
from typing import get_args

from atlas.store import waits
from atlas.tools.run_counts import WaitsOn

_ENGINE = Path(__file__).resolve().parents[2] / "atlas"

# A wait spelt out in SQL: `wait_reason='budget'`, `wait_reason IN ('a','b')`. A wait bound in
# through `?` goes unread: writers take a `Wait`, which pyright holds, but a word written into the
# bound values themselves passes.
_SQL_SPELT = re.compile(r"wait_reason\s*!?=\s*'([^']*)'")
_SQL_LISTED = re.compile(r"wait_reason\s+(?:NOT\s+)?IN\s*\(([^)]*)\)", re.I)
# The names a wait is written or read under in Python: a task's or row's `wait_reason`, a tool's
# `waits_on`.
_WAIT_NAMES = {"wait_reason", "waits_on"}
# A wait is one word or several joined by hyphens: a busy provider's `wait_reason` is the user's
# words for why it waits (`integrations.errors`), never a wait.
_WAIT_WORD = re.compile(r"[\w-]+")
# The files that list waits by name, from before readers were held to asking a kind or a named
# group: each with why, so the list only shrinks.
LISTS_WAITS = {
    "atlas/store/task_progress.py": "the two waits a retry row times (`_RETRY_DUE`), listed "
    "beside the retry that writes them",
}


def _names_a_wait(node: ast.AST) -> bool:
    """Whether `node` is a wait: `wait_reason`, `task.wait_reason` or `row["wait_reason"]`."""
    if isinstance(node, ast.Name):
        return node.id in _WAIT_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr in _WAIT_NAMES
    if isinstance(node, ast.Subscript):
        return isinstance(node.slice, ast.Constant) and node.slice.value in _WAIT_NAMES
    return False


def _words(value: ast.AST | None) -> set[str]:
    """The waits `value` spells: a word, or a tuple, list or set of them."""
    each = value.elts if isinstance(value, ast.Tuple | ast.List | ast.Set) else [value]
    return {
        one.value
        for one in each
        if isinstance(one, ast.Constant)
        and isinstance(one.value, str)
        and _WAIT_WORD.fullmatch(one.value)
    }


def _python_waits(tree: ast.AST) -> set[str]:
    """The waits Python assigns, compares, passes or keys under a wait's name."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(map(_names_a_wait, targets)):
                found |= _words(node.value)
        elif isinstance(node, ast.Compare) and any(
            map(_names_a_wait, [node.left, *node.comparators])
        ):
            found |= {word for side in node.comparators for word in _words(side)}
            found |= _words(node.left)
        elif isinstance(node, ast.keyword) and node.arg in _WAIT_NAMES:
            found |= _words(node.value)
        elif isinstance(node, ast.Dict):
            found |= {
                word
                for key, value in zip(node.keys, node.values, strict=True)
                if isinstance(key, ast.Constant) and key.value in _WAIT_NAMES
                for word in _words(value)
            }
    return found


def spelt_waits(source: str) -> set[str]:
    """Every wait `source` spells out, in its SQL or its Python."""
    named = set(_SQL_SPELT.findall(source))
    for listed in _SQL_LISTED.findall(source):
        named |= set(re.findall(r"['\"]([^'\"]+)['\"]", listed))
    return named | _python_waits(ast.parse(source))


def listed_waits(source: str) -> list[int]:
    """The line of each list of two or more waits `source` spells out: `wait_reason IN ('a','b')`
    in its SQL, `task.wait_reason in ("a", "b")` in its Python."""
    lines = [
        source.count("\n", 0, listed.start()) + 1
        for listed in _SQL_LISTED.finditer(source)
        if len(re.findall(r"['\"]([^'\"]+)['\"]", listed.group(1))) >= 2
    ]
    lines += [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Compare)
        and _names_a_wait(node.left)
        and any(
            isinstance(op, ast.In | ast.NotIn) and len(_words(side)) >= 2
            for op, side in zip(node.ops, node.comparators, strict=True)
        )
    ]
    return sorted(set(lines))


def test_every_wait_is_declared_with_its_kind_and_meaning() -> None:
    assert set(waits.WAITS) == set(get_args(waits.Wait.__value__))
    assert set(waits.WAIT_MEANINGS) == set(waits.WAITS)
    kinds = {kind: set(waits.of(kinds=(kind,))) for kind in get_args(waits.WaitKind.__value__)}
    # A wait on the user, a limit and Atlas's own work, one of each, as the user would name them.
    assert "approval" in kinds["user"]
    assert "budget" in kinds["limit"] and "provider" in kinds["limit"]
    assert "children" in kinds["own_work"]
    assert set().union(*kinds.values()) == set(waits.WAITS)


def test_every_wait_the_code_spells_out_is_declared() -> None:
    found: dict[str, set[str]] = {}
    for path in _ENGINE.rglob("*.py"):
        for wait in spelt_waits(path.read_text()) - set(waits.WAITS):
            found.setdefault(wait, set()).add(str(path.relative_to(_ENGINE.parent)))
    assert not found, (
        f"{found} write or read waits atlas/store/waits.py doesn't declare: declare each in WAITS "
        "(and Wait) with its kind and meaning"
    )


def test_readers_ask_a_kind_or_a_named_group_instead_of_listing_waits() -> None:
    found: dict[str, list[int]] = {}
    for path in sorted(_ENGINE.rglob("*.py")):
        if path != _ENGINE / "store" / "waits.py" and (lines := listed_waits(path.read_text())):
            found[str(path.relative_to(_ENGINE.parent))] = lines
    listing = {path: lines for path, lines in found.items() if path not in LISTS_WAITS}

    assert not listing, (
        f"{listing} list waits by name: ask a kind or a named group in atlas/store/waits.py "
        "(`waits.of(kinds=..., meanings=...)`, or a group declared there) instead"
    )
    assert set(LISTS_WAITS) <= set(found), (
        f"{set(LISTS_WAITS) - set(found)} list no waits now: take them out of LISTS_WAITS"
    )


def test_the_check_sees_every_shape_of_a_list_of_waits() -> None:
    source = textwrap.dedent(
        """
        SQL = "SELECT id FROM tasks WHERE wait_reason IN ('a','b')"
        ONE = "SELECT id FROM tasks WHERE wait_reason IN ('a')"
        BOUND = f"SELECT id FROM tasks WHERE wait_reason IN ({marks})"
        waiting = task.wait_reason in ("c", "d") or row["wait_reason"] not in {"e", "f"}
        alone = task.wait_reason in ("g",)
        """
    )

    assert listed_waits(source) == [2, 5]


def test_the_check_sees_every_shape_of_a_spelt_wait() -> None:
    source = textwrap.dedent(
        """
        SQL = "UPDATE tasks SET wait_reason='a' WHERE wait_reason IN ('b', 'c')"
        task.wait_reason = "d"
        wait_reason: Wait = "e"
        waiting = row["wait_reason"] == "f" or task.wait_reason in ("g", "h")
        ROW = {"wait_reason": "i"}
        start(wait_reason="j", waits_on="k")
        busy = ProviderBusy(wait_reason="it limits how often Atlas may ask")
        bound = ("UPDATE tasks SET wait_reason=? WHERE id=?", (reason, task.id))
        """
    )

    assert spelt_waits(source) == set("abcdefghijk")


def test_what_a_tool_waits_on_is_a_declared_wait() -> None:
    assert set(get_args(WaitsOn.__value__)) <= set(waits.WAITS)
