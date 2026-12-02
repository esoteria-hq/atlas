"""A test waiting for the engine fails only on a hang: every deadline, timeout and polling budget it
waits against is `HANG_GUARD` (`tests/waits.py`), never a budget sized to the normal case, which a
machine busy with parallel suites outruns (2026-11-08: four rows of `docs/flaky-tests.md`)."""

import ast
import textwrap
from collections.abc import Iterator
from pathlib import Path

TESTS = Path(__file__).parent
_SCOPES = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_CLOCKS = {
    "time.monotonic()",
    "monotonic()",
    "time.time()",
    "time.perf_counter()",
    "perf_counter()",
    "loop.time()",
    "asyncio.get_running_loop().time()",
}
_SLEEPS = {"time.sleep", "sleep", "asyncio.sleep", "anyio.sleep", "trio.sleep"}
# The calls that wait for something with a timeout, and where each takes it: the argument's
# position (None for keyword only) and keyword.
_TIMEOUT_AT: dict[str, tuple[int | None, str]] = {
    "asyncio.wait_for": (1, "timeout"),
    "anyio.fail_after": (0, "delay"),
    "fail_after": (0, "delay"),
    "asyncio.timeout": (0, "delay"),
    "asyncio.wait": (None, "timeout"),
    "subprocess.run": (None, "timeout"),
}
# Methods that wait with a `timeout=`: a queue's `get`, a future's `result`, a lock's `acquire`.
_TIMED_BY_KEYWORD = {"get", "result", "acquire"}
# The modules whose clocks, sleeps and waits the check names, so a name imported from one
# (`from asyncio import wait_for`, `import asyncio as aio`) reads as the module's own.
_WAITING_MODULES = {"asyncio", "anyio", "trio", "time", "subprocess"}


class _FullNames(ast.NodeTransformer):
    """Writes each name imported from a waiting module as that module's: `wait_for` as
    `asyncio.wait_for`, `aio.sleep` as `asyncio.sleep`."""

    def __init__(self, tree: ast.AST) -> None:
        self.names: dict[str, ast.expr] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in _WAITING_MODULES:
                for each in node.names:
                    self.names[each.asname or each.name] = ast.Attribute(
                        ast.Name(node.module, ast.Load()), each.name, ast.Load()
                    )
            elif isinstance(node, ast.Import):
                for each in node.names:
                    if each.name in _WAITING_MODULES and each.asname:
                        self.names[each.asname] = ast.Name(each.name, ast.Load())

    def visit_Name(self, node: ast.Name) -> ast.expr:
        if isinstance(node.ctx, ast.Load) and node.id in self.names:
            return ast.copy_location(self.names[node.id], node)
        return node


def _own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of `scope` outside the functions nested in it."""
    for child in ast.iter_child_nodes(scope):
        if isinstance(child, _SCOPES):
            continue
        yield child
        yield from _own_nodes(child)


def _is_hang_guard(budget: ast.expr) -> bool:
    return ast.unparse(budget) in {"HANG_GUARD", "None"}


def _deadline_budget(value: ast.AST) -> ast.expr | None:
    """What `<clock>() + <budget>` (or `<budget> + <clock>()`) adds, when `value` is that."""
    if not (isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add)):
        return None
    if ast.unparse(value.left) in _CLOCKS:
        return value.right
    if ast.unparse(value.right) in _CLOCKS:
        return value.left
    return None


def _deadlines(scope: ast.AST) -> Iterator[tuple[str, ast.expr, int]]:
    """Each name `scope` binds to a deadline, with its budget and line."""
    for node in _own_nodes(scope):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            pairs = (
                zip(target.elts, node.value.elts, strict=False)
                if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple)
                else [(target, node.value)]
            )
            for name, value in pairs:
                budget = _deadline_budget(value)
                if isinstance(name, ast.Name) and budget is not None:
                    yield name.id, budget, node.lineno


def _waits_for_something(scope: ast.AST, name: str) -> bool:
    """Whether the deadline `name` bounds a wait for something to happen: it is held against the
    clock somewhere other than a quiet window, which is only ever `while <clock>() < deadline:`
    with nothing ending it early. A time handed on (`check_at`, `taken_since`) is no wait."""
    windows = [
        node
        for node in _own_nodes(scope)
        if isinstance(node, ast.While)
        and ast.unparse(node.test) in {f"{clock} < {name}" for clock in _CLOCKS}
        and not any(isinstance(each, ast.Break | ast.Return) for each in _own_nodes(node))
    ]
    tests_of_windows = {id(each) for window in windows for each in ast.walk(window.test)}
    held = [
        node
        for node in _own_nodes(scope)
        if isinstance(node, ast.Compare | ast.BinOp)
        and id(node) not in tests_of_windows
        and any(clock in ast.unparse(node) for clock in _CLOCKS)
    ]
    return any(
        isinstance(each, ast.Name) and each.id == name for node in held for each in ast.walk(node)
    )


def _argument(call: ast.Call, position: int | None, keyword: str) -> ast.expr | None:
    for each in call.keywords:
        if each.arg == keyword:
            return each.value
    if position is not None and len(call.args) > position:
        return call.args[position]
    return None


def _seconds(value: ast.expr) -> bool:
    """Whether `value` reads as a number of seconds: a number, a constant, or sums of them."""
    if isinstance(value, ast.Constant):
        return isinstance(value.value, int | float) and not isinstance(value.value, bool)
    if isinstance(value, ast.Name):
        return value.id.lstrip("_").isupper()
    if isinstance(value, ast.BinOp):
        return _seconds(value.left) and _seconds(value.right)
    return False


def _timeout(call: ast.Call) -> ast.expr | None:
    """The timeout `call` waits for something with, when it is such a wait: `asyncio.wait_for`,
    `fail_after`, an event's, condition's or process's `.wait`, a thread's or process's `.join`,
    `communicate`, a socket's `settimeout` (but 0, non-blocking), a queue's, future's or lock's
    `timeout=`, `subprocess.run(timeout=)`, and `asyncio.to_thread(<x>.wait, <timeout>)`."""
    name = ast.unparse(call.func)
    if name in _TIMEOUT_AT:
        return _argument(call, *_TIMEOUT_AT[name])
    if not isinstance(call.func, ast.Attribute):
        return None
    if call.func.attr == "settimeout":
        # `settimeout(0)` makes the socket non-blocking: it never waits.
        budget = _argument(call, 0, "value")
        return None if isinstance(budget, ast.Constant) and budget.value == 0 else budget
    if call.func.attr in _TIMED_BY_KEYWORD:
        # A dict's `get(key)` takes no timeout, so only `timeout=` counts.
        return _argument(call, None, "timeout")
    if call.func.attr in {"wait", "join", "communicate"}:
        # A helper's `wait(task_id)` or a string's `join(parts)` takes something else first, so
        # only seconds or `timeout=` is a timeout.
        budget = _argument(call, None if call.func.attr == "communicate" else 0, "timeout")
        timed = any(each.arg == "timeout" for each in call.keywords)
        if call.func.attr == "join" and not isinstance(budget, ast.Constant):
            return budget if timed else None
        return budget if timed or (budget is not None and _seconds(budget)) else None
    if name in {"asyncio.to_thread", "anyio.to_thread.run_sync"} and len(call.args) > 1:
        waited = call.args[0]
        if isinstance(waited, ast.Attribute) and waited.attr in {"wait", "join"}:
            return call.args[1]
    return None


def _outside_loops(node: ast.AST) -> Iterator[ast.AST]:
    """`node` and what it holds, short of the loops and functions in it."""
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While, *_SCOPES)):
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from _outside_loops(child)


def _loop_nodes(loop: ast.For | ast.AsyncFor) -> Iterator[ast.AST]:
    """The nodes of `loop`'s body outside the loops and functions nested in it."""
    for statement in loop.body:
        yield from _outside_loops(statement)


def _sleeps(node: ast.AST) -> bool:
    """Whether `node` sleeps for some time; `sleep(0)` only lets other work run."""
    return (
        isinstance(node, ast.Call)
        and ast.unparse(node.func) in _SLEEPS
        and not (node.args and ast.unparse(node.args[0]) in {"0", "0.0"})
    )


def _polls(loop: ast.For | ast.AsyncFor) -> bool:
    """Whether `loop` counts its way through a wait: `for _ in range(n)` that sleeps between tries,
    whether it stops early once it finds what it waited for or asserts it after the last. One
    that yields paces what a fake sends (a stream's keep-alives), and waits for nothing."""
    counted = isinstance(loop.iter, ast.Call) and ast.unparse(loop.iter.func) == "range"
    own = list(_loop_nodes(loop))
    paces = any(isinstance(node, ast.Yield | ast.YieldFrom) for node in own)
    return counted and not paces and any(_sleeps(node) for node in own)


def short_waits_in(source: str, where: str) -> list[str]:
    """Each wait in `source` whose budget is other than `HANG_GUARD`, with `where` it is."""
    tree = ast.parse(source)
    tree = _FullNames(tree).visit(tree)
    found: list[str] = []
    for scope in ast.walk(tree):
        if not isinstance(scope, _SCOPES):
            continue
        for name, budget, line in _deadlines(scope):
            if not _is_hang_guard(budget) and _waits_for_something(scope, name):
                found.append(f"{where}:{line} waits {ast.unparse(budget)}")
        for node in _own_nodes(scope):
            if isinstance(node, ast.Call):
                budget = _timeout(node)
                if budget is not None and not _is_hang_guard(budget):
                    found.append(f"{where}:{node.lineno} waits {ast.unparse(budget)}")
            elif isinstance(node, ast.For | ast.AsyncFor) and _polls(node):
                found.append(f"{where}:{node.lineno} polls {ast.unparse(node.iter)} times")
    return found


def short_waits(path: Path) -> list[str]:
    """Each wait in `path` whose budget is other than `HANG_GUARD`."""
    return short_waits_in(path.read_text(), str(path.relative_to(TESTS.parent)))


def test_every_wait_for_the_engine_lasts_until_a_hang() -> None:
    # The hang guard's own module holds the one short wait, `quiet_for`.
    found = [
        each
        for path in sorted(TESTS.rglob("*.py"))
        if path != TESTS / "waits.py"
        for each in short_waits(path)
    ]

    assert found == [], (
        "Wait until HANG_GUARD (tests/waits.py), let a quiet stretch pass with quiet_for, or move "
        "the engine's clock where time is the subject (tests/fakes/clock.py):\n" + "\n".join(found)
    )


def test_the_check_sees_every_shape_of_a_short_wait() -> None:
    source = textwrap.dedent(
        """
        async def waits(event, thread, process, done, check, release):
            assert event.wait(5)
            assert event.wait(timeout=SHORT)
            thread.join(timeout=10)
            thread.join(3)
            process.wait(timeout=10)
            await asyncio.wait_for(done.wait(), 10)
            await asyncio.wait_for(done.wait(), timeout=2)
            with anyio.fail_after(5):
                pass
            assert await asyncio.to_thread(release.wait, 5)
            ends = time.time() + 5
            while not check():
                assert time.time() < ends
            stop = time.perf_counter() + 5
            while not check():
                assert time.perf_counter() < stop
            for _ in range(100):
                if check():
                    break
                time.sleep(0.05)

        async def _until(check, seconds=5):
            for _ in range(int(seconds / 0.005)):
                if check():
                    return
                await asyncio.sleep(0.005)

        def more(listener, queue, future, lock):
            listener.settimeout(3)
            queue.get(timeout=5)
            future.result(timeout=5)
            lock.acquire(timeout=5)
            subprocess.run(["x"], timeout=10)
            for _ in range(4):
                time.sleep(0.5)

        from asyncio import wait_for
        from time import monotonic as now

        async def imported(done, check):
            await wait_for(done.wait(), 5)
            ends = 5 + now()
            while not check():
                assert now() < ends
        """
    )

    lines = sorted(
        int(each.split(" ")[0].removeprefix("x:")) for each in short_waits_in(source, "x")
    )

    # Every line of `waits` but `pass` and the loops' insides, `_until`'s counted loop, every
    # line of `more` but its loop's inside, and `imported`'s wait and its deadline written budget
    # first, each through a name imported from its module.
    assert lines == [3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 16, 19, 25, 31, 32, 33, 34, 35, 36, 43, 44]


def test_the_check_lets_the_hang_guard_and_quiet_windows_pass() -> None:
    source = textwrap.dedent(
        """
        async def waits(event, thread, done, check):
            assert event.wait(HANG_GUARD)
            thread.join(timeout=HANG_GUARD)
            await asyncio.wait_for(done.wait(), HANG_GUARD)
            print(", ".join(parts))
            assert quiet_for(0.2, check)
            window = time.monotonic() + 0.3
            while time.monotonic() < window:
                time.sleep(0.05)
            for each in range(3):
                start(each)
            listener.settimeout(HANG_GUARD)
            listener.settimeout(0)
            subprocess.run(["x"], timeout=HANG_GUARD)
            assert cache.get(key)
            for _ in range(3):
                clock.now += 1
                await asyncio.sleep(0)

        async def keep_alives(seconds):
            for _ in range(int(seconds / 0.5)):
                await asyncio.sleep(0.5)
                yield ": keep-alive"
        """
    )

    assert short_waits_in(source, "x") == []
