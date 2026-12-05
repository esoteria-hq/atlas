"""A transaction never spans an `await`: the profile's connection is shared by everything on the
event loop, so another coroutine's writes would land in the open transaction, and commit or roll
back with it (`atlas.store.db.transaction`). This fails an `await`, `async for` or `async with`
in the body of `with transaction(...)` or `with <connection>:` anywhere in `atlas/`."""

import ast
import textwrap
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[2] / "atlas"
# What a `with` names that holds the profile's connection open as a transaction.
_CONNECTIONS = {"connection", "database", "db", "conn"}
_AWAITS = (ast.Await, ast.AsyncFor, ast.AsyncWith)
# A function defined inside the block runs when called, not inside the transaction.
_ELSEWHERE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
THE_FIX = "finish the awaits before the transaction opens, or split it into one before and after"


def _a_transaction(item: ast.withitem) -> bool:
    held = item.context_expr
    if isinstance(held, ast.Call):
        called = held.func
        return (isinstance(called, ast.Name) and called.id == "transaction") or (
            isinstance(called, ast.Attribute) and called.attr == "transaction"
        )
    if isinstance(held, ast.Name):
        return held.id in _CONNECTIONS
    return isinstance(held, ast.Attribute) and held.attr.lstrip("_") in _CONNECTIONS


def _awaits_in(body: list[ast.stmt]) -> list[int]:
    lines: list[int] = []
    waiting: list[ast.AST] = list(body)
    while waiting:
        node = waiting.pop()
        if isinstance(node, _ELSEWHERE):
            continue
        if isinstance(node, _AWAITS):
            lines.append(node.lineno)
        waiting.extend(ast.iter_child_nodes(node))
    return sorted(lines)


def awaits_inside_transactions(source: str) -> list[int]:
    """The line of each `await` in `source` that runs inside an open transaction."""
    return sorted(
        line
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.With) and any(map(_a_transaction, node.items))
        for line in _awaits_in(node.body)
    )


def test_no_transaction_in_the_engine_spans_an_await() -> None:
    found = [
        f"{path.relative_to(_ENGINE.parent)}:{line}"
        for path in sorted(_ENGINE.rglob("*.py"))
        for line in awaits_inside_transactions(path.read_text())
    ]

    assert not found, f"{found} await inside an open transaction: {THE_FIX}"


def test_the_check_sees_each_shape_of_an_await_in_a_transaction() -> None:
    source = textwrap.dedent(
        """
        async def writes(database, connection, self):
            with transaction(database):
                await a()
            with db.transaction(connection), other():
                async for _ in b():
                    pass
            with connection:
                async with c():
                    pass
            with self._database:
                if ready:
                    await d()
            with transaction(database):
                async def later():
                    await e()
            with open(path):
                await f()
            await g()
        """
    )

    assert awaits_inside_transactions(source) == [4, 6, 9, 13]
