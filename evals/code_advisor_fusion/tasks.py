"""Curated git-repository coding tasks with hidden pytest verifiers for `code_advisor_fusion`."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from atlas import paths


@dataclass(frozen=True)
class CodingTask:
    """One self-contained git repo task with buggy starter files and hidden verification tests."""

    task_id: str
    category: str
    prompt: str
    files: dict[str, str]
    hidden_test_source: str


TASKS: tuple[CodingTask, ...] = (
    CodingTask(
        task_id="interval_merge_boundaries",
        category="edge-cases",
        prompt=(
            "Fix `merge_intervals` and `subtract_interval` in `intervals.py` so unsorted, "
            "overlapping, touching (`[1, 3]` + `[3, 5]`), duplicate, negative, and empty inputs "
            "all work cleanly without mutating caller lists. Run `pytest` to verify."
        ),
        files={
            "AGENTS.md": "Keep functions pure (never mutate input lists) and verify with pytest.\n",
            "intervals.py": (
                "from __future__ import annotations\n\n"
                "def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:\n"
                "    if not intervals:\n"
                "        return []\n"
                "    intervals.sort()\n"
                "    merged = [intervals[0]]\n"
                "    for start, end in intervals[1:]:\n"
                "        prev_start, prev_end = merged[-1]\n"
                "        if start < prev_end:\n"
                "            merged[-1] = (prev_start, end)\n"
                "        else:\n"
                "            merged.append((start, end))\n"
                "    return merged\n\n"
                "def subtract_interval(\n"
                "    intervals: list[tuple[int, int]], cut: tuple[int, int]\n"
                ") -> list[tuple[int, int]]:\n"
                "    c_start, c_end = cut\n"
                "    out: list[tuple[int, int]] = []\n"
                "    for start, end in merge_intervals(intervals):\n"
                "        if end <= c_start or start >= c_end:\n"
                "            out.append((start, end))\n"
                "        elif start < c_start:\n"
                "            out.append((start, c_start))\n"
                "    return out\n"
            ),
            "test_intervals.py": (
                "from intervals import merge_intervals\n\n"
                "def test_basic_overlap() -> None:\n"
                "    assert merge_intervals([(1, 4), (2, 5)]) == [(1, 5)]\n"
            ),
        },
        hidden_test_source=(
            "from intervals import merge_intervals, subtract_interval\n\n"
            "def test_merge_touching_contained_negative_and_pure() -> None:\n"
            "    raw = [(3, 5), (1, 3), (-5, -1), (-4, -2), (10, 12), (10, 12)]\n"
            "    snap = list(raw)\n"
            "    assert merge_intervals(raw) == [(-5, -1), (1, 5), (10, 12)]\n"
            "    assert raw == snap\n"
            "    assert merge_intervals([]) == []\n\n"
            "def test_subtract_splits_middle_and_trims_right() -> None:\n"
            "    assert subtract_interval([(0, 10)], (3, 7)) == [(0, 3), (7, 10)]\n"
            "    assert subtract_interval([(0, 10)], (0, 4)) == [(4, 10)]\n"
            "    assert subtract_interval([(0, 10)], (0, 10)) == []\n"
            "    assert subtract_interval([(0, 10)], (5, 5)) == [(0, 10)]\n"
        ),
    ),
    CodingTask(
        task_id="lru_ttl_eviction",
        category="state-machine",
        prompt=(
            "Fix `TTLCache` in `cache.py` so expired entries are never returned, never count "
            "against capacity when inserting a new key, and updating an existing key refreshes "
            "both its TTL and LRU recency. Run `pytest` to verify."
        ),
        files={
            "cache.py": (
                "from __future__ import annotations\n"
                "from collections import OrderedDict\n"
                "from collections.abc import Callable\n\n"
                "class TTLCache:\n"
                "    def __init__(\n"
                "        self, capacity: int, ttl_s: float, clock: Callable[[], float]\n"
                "    ) -> None:\n"
                "        self.capacity = capacity\n"
                "        self.ttl_s = ttl_s\n"
                "        self._clock = clock\n"
                "        self._data: OrderedDict[str, tuple[object, float]] = OrderedDict()\n\n"
                "    def get(self, key: str) -> object | None:\n"
                "        if key not in self._data:\n"
                "            return None\n"
                "        value, expires_at = self._data[key]\n"
                "        if self._clock() > expires_at:\n"
                "            return None\n"
                "        return value\n\n"
                "    def put(self, key: str, value: object) -> None:\n"
                "        if len(self._data) >= self.capacity and key not in self._data:\n"
                "            self._data.popitem(last=False)\n"
                "        self._data[key] = (value, self._clock() + self.ttl_s)\n"
            ),
            "test_cache.py": (
                "from cache import TTLCache\n\n"
                "def test_put_get() -> None:\n"
                "    now = [0.0]\n"
                "    c = TTLCache(2, 10.0, lambda: now[0])\n"
                "    c.put('a', 1)\n"
                "    assert c.get('a') == 1\n"
            ),
        },
        hidden_test_source=(
            "from cache import TTLCache\n\n"
            "def test_lru_recency_and_expired_eviction() -> None:\n"
            "    now = [0.0]\n"
            "    c = TTLCache(2, 5.0, lambda: now[0])\n"
            "    c.put('a', 1)\n"
            "    now[0] = 2.0\n"
            "    c.put('b', 2)\n"
            "    assert c.get('a') == 1\n"
            "    now[0] = 3.0\n"
            "    c.put('c', 3)\n"
            "    assert c.get('b') is None\n"
            "    assert c.get('a') == 1\n"
            "    now[0] = 6.0\n"
            "    c.put('d', 4)\n"
            "    assert c.get('c') == 3\n"
            "    assert c.get('d') == 4\n\n"
            "def test_update_refreshes_ttl_and_recency() -> None:\n"
            "    now = [0.0]\n"
            "    c = TTLCache(2, 5.0, lambda: now[0])\n"
            "    c.put('a', 1)\n"
            "    c.put('b', 2)\n"
            "    now[0] = 4.0\n"
            "    c.put('a', 10)\n"
            "    now[0] = 6.0\n"
            "    assert c.get('a') == 10\n"
            "    assert c.get('b') is None\n"
        ),
    ),
    CodingTask(
        task_id="semver_prerelease_sort",
        category="parser",
        prompt=(
            "Fix `compare_versions` and `sort_versions` in `semver.py` to follow SemVer 2.0 "
            "precedence: numeric core comparison, pre-release lower than release, numeric "
            "pre-release identifiers compared numerically and always lower than non-numeric "
            "identifiers, and build metadata (`+...`) ignored for precedence. Verify with `pytest`."
        ),
        files={
            "semver.py": (
                "from __future__ import annotations\n\n"
                "def compare_versions(left: str, right: str) -> int:\n"
                "    if left == right:\n"
                "        return 0\n"
                "    l_parts = tuple(int(p) for p in left.split('-')[0].split('.'))\n"
                "    r_parts = tuple(int(p) for p in right.split('-')[0].split('.'))\n"
                "    if l_parts != r_parts:\n"
                "        return -1 if l_parts < r_parts else 1\n"
                "    return -1 if left < right else 1\n\n"
                "def sort_versions(versions: list[str]) -> list[str]:\n"
                "    from functools import cmp_to_key\n"
                "    return sorted(versions, key=cmp_to_key(compare_versions))\n"
            ),
            "test_semver.py": (
                "from semver import compare_versions\n\n"
                "def test_core() -> None:\n"
                "    assert compare_versions('1.2.0', '1.10.0') == -1\n"
            ),
        },
        hidden_test_source=(
            "from semver import compare_versions, sort_versions\n\n"
            "def test_semver_precedence_and_build_metadata() -> None:\n"
            "    expected = [\n"
            "        '1.0.0-alpha',\n"
            "        '1.0.0-alpha.1',\n"
            "        '1.0.0-alpha.2',\n"
            "        '1.0.0-alpha.10',\n"
            "        '1.0.0-alpha.beta',\n"
            "        '1.0.0-beta',\n"
            "        '1.0.0-beta.2',\n"
            "        '1.0.0-beta.11',\n"
            "        '1.0.0-rc.1',\n"
            "        '1.0.0',\n"
            "    ]\n"
            "    assert sort_versions(list(reversed(expected))) == expected\n"
            "    assert compare_versions('1.0.0+build.1', '1.0.0+build.2') == 0\n"
            "    assert compare_versions('1.0.0-1+abc', '1.0.0-alpha+def') == -1\n"
        ),
    ),
    CodingTask(
        task_id="csv_quoted_newlines",
        category="parser",
        prompt=(
            "Fix `parse_csv` in `csv_lite.py` so it correctly handles RFC-4180 quoted fields "
            'containing commas, doubled quotes (`""`), CRLF/LF line endings, and embedded '
            "newlines inside quoted fields, without trailing phantom empty rows. Run `pytest`."
        ),
        files={
            "csv_lite.py": (
                "from __future__ import annotations\n\n"
                "def parse_csv(text: str) -> list[list[str]]:\n"
                "    rows: list[list[str]] = []\n"
                "    for line in text.splitlines():\n"
                "        rows.append([cell.strip('\"') for cell in line.split(',')])\n"
                "    return rows\n"
            ),
            "test_csv_lite.py": (
                "from csv_lite import parse_csv\n\n"
                "def test_simple() -> None:\n"
                "    assert parse_csv('a,b\\n1,2\\n') == [['a', 'b'], ['1', '2']]\n"
            ),
        },
        hidden_test_source=(
            "from csv_lite import parse_csv\n\n"
            "def test_quoted_commas_escaped_quotes_and_newlines() -> None:\n"
            "    raw = (\n"
            "        'name,note\\r\\n\"Ada, Lovelace\",'\n"
            '        \'"Line 1\\n""quoted"" line 2"\\r\\nBob,\\r\\n\'\n'
            "    )\n"
            "    assert parse_csv(raw) == [\n"
            "        ['name', 'note'],\n"
            "        ['Ada, Lovelace', 'Line 1\\n\"quoted\" line 2'],\n"
            "        ['Bob', ''],\n"
            "    ]\n"
            "    assert parse_csv('') == []\n"
        ),
    ),
    CodingTask(
        task_id="dag_cycle_toposort",
        category="algorithms",
        prompt=(
            "Fix `topo_sort` in `dag.py` so it returns the lexicographically smallest valid "
            "topological order (including isolated/referenced-only nodes) and raises `CycleError` "
            "carrying the list of nodes participating in the cycle when a cycle exists. "
            "Run `pytest`."
        ),
        files={
            "dag.py": (
                "from __future__ import annotations\n\n"
                "class CycleError(ValueError):\n"
                "    def __init__(self, nodes: list[str]) -> None:\n"
                "        super().__init__(f'Cycle detected: {nodes}')\n"
                "        self.nodes = nodes\n\n"
                "def topo_sort(deps: dict[str, list[str]]) -> list[str]:\n"
                "    order: list[str] = []\n"
                "    visited: set[str] = set()\n"
                "    def visit(node: str) -> None:\n"
                "        if node in visited:\n"
                "            return\n"
                "        visited.add(node)\n"
                "        for dep in deps.get(node, []):\n"
                "            visit(dep)\n"
                "        order.append(node)\n"
                "    for key in deps:\n"
                "        visit(key)\n"
                "    return order\n"
            ),
            "test_dag.py": (
                "from dag import topo_sort\n\n"
                "def test_linear() -> None:\n"
                "    assert topo_sort({'b': ['a'], 'a': []}) == ['a', 'b']\n"
            ),
        },
        hidden_test_source=(
            "import pytest\n"
            "from dag import CycleError, topo_sort\n\n"
            "def test_lexicographic_order_and_implicit_nodes() -> None:\n"
            "    deps = {'d': ['b', 'c'], 'b': ['a'], 'c': ['a']}\n"
            "    assert topo_sort(deps) == ['a', 'b', 'c', 'd']\n"
            "    assert topo_sort({'z': [], 'a': [], 'm': ['a']}) == ['a', 'm', 'z']\n\n"
            "def test_cycle_raises_with_cycle_nodes() -> None:\n"
            "    with pytest.raises(CycleError) as exc:\n"
            "        topo_sort({'a': ['b'], 'b': ['c'], 'c': ['a'], 'ok': []})\n"
            "    assert set(exc.value.nodes) >= {'a', 'b', 'c'}\n"
            "    assert 'ok' not in exc.value.nodes\n"
        ),
    ),
    CodingTask(
        task_id="rate_limiter_token_bucket",
        category="concurrency-edge",
        prompt=(
            "Fix `TokenBucket` in `limiter.py` so `allow(cost)` refills proportionally to elapsed "
            "time, clamps tokens to `capacity`, rejects non-positive costs with `ValueError`, "
            "handles clock regressions safely without losing tokens, and exposes "
            "`retry_after(cost)`. Verify with `pytest`."
        ),
        files={
            "limiter.py": (
                "from __future__ import annotations\n"
                "from collections.abc import Callable\n\n"
                "class TokenBucket:\n"
                "    def __init__(\n"
                "        self, capacity: float, refill_per_s: float, clock: Callable[[], float]\n"
                "    ) -> None:\n"
                "        self.capacity = capacity\n"
                "        self.refill_per_s = refill_per_s\n"
                "        self._clock = clock\n"
                "        self._tokens = capacity\n"
                "        self._last = clock()\n\n"
                "    def allow(self, cost: float = 1.0) -> bool:\n"
                "        now = self._clock()\n"
                "        self._tokens += (now - self._last) * self.refill_per_s\n"
                "        self._last = now\n"
                "        if self._tokens >= cost:\n"
                "            self._tokens -= cost\n"
                "            return True\n"
                "        return False\n\n"
                "    def retry_after(self, cost: float = 1.0) -> float:\n"
                "        return 0.0\n"
            ),
            "test_limiter.py": (
                "from limiter import TokenBucket\n\n"
                "def test_basic_burst() -> None:\n"
                "    now = [0.0]\n"
                "    b = TokenBucket(2.0, 1.0, lambda: now[0])\n"
                "    assert b.allow()\n"
            ),
        },
        hidden_test_source=(
            "import pytest\n"
            "from limiter import TokenBucket\n\n"
            "def test_clamp_clock_regression_and_retry_after() -> None:\n"
            "    now = [10.0]\n"
            "    b = TokenBucket(3.0, 2.0, lambda: now[0])\n"
            "    now[0] = 20.0\n"
            "    assert b.allow(3.0)\n"
            "    assert not b.allow(1.0)\n"
            "    assert b.retry_after(1.0) == pytest.approx(0.5)\n"
            "    now[0] = 15.0\n"
            "    assert b.retry_after(1.0) == pytest.approx(0.5)\n"
            "    with pytest.raises(ValueError):\n"
            "        b.allow(0.0)\n"
            "    with pytest.raises(ValueError):\n"
            "        b.allow(-1.0)\n"
        ),
    ),
    CodingTask(
        task_id="json_patch_atomic",
        category="atomicity",
        prompt=(
            "Fix `apply_patch` in `json_patch.py` to support JSON Pointer escaping (`~1` -> `/`, "
            "`~0` -> `~`), list append with `-`, and strictly atomic application so a failing "
            "later op raises `PatchError` without mutating the input document. "
            "Verify with `pytest`."
        ),
        files={
            "json_patch.py": (
                "from __future__ import annotations\n"
                "from typing import Any\n\n"
                "class PatchError(ValueError):\n"
                "    pass\n\n"
                "def apply_patch(doc: Any, ops: list[dict[str, Any]]) -> Any:\n"
                "    for op in ops:\n"
                "        parts = op['path'].lstrip('/').split('/')\n"
                "        cur = doc\n"
                "        for part in parts[:-1]:\n"
                "            cur = cur[int(part) if isinstance(cur, list) else part]\n"
                "        last = parts[-1]\n"
                "        if op['op'] == 'replace':\n"
                "            cur[last] = op['value']\n"
                "        elif op['op'] == 'add':\n"
                "            cur[last] = op['value']\n"
                "        elif op['op'] == 'remove':\n"
                "            del cur[last]\n"
                "    return doc\n"
            ),
            "test_json_patch.py": (
                "from json_patch import apply_patch\n\n"
                "def test_replace() -> None:\n"
                "    patch = [{'op': 'replace', 'path': '/a', 'value': 2}]\n"
                "    assert apply_patch({'a': 1}, patch) == {'a': 2}\n"
            ),
        },
        hidden_test_source=(
            "import pytest\n"
            "from json_patch import PatchError, apply_patch\n\n"
            "def test_escaping_append_and_atomic_rollback() -> None:\n"
            "    doc = {'a/b': {'c~d': [1, 2]}, 'keep': True}\n"
            "    out = apply_patch(\n"
            "        doc,\n"
            "        [\n"
            "            {'op': 'add', 'path': '/a~1b/c~0d/-', 'value': 3},\n"
            "            {'op': 'replace', 'path': '/keep', 'value': False},\n"
            "        ],\n"
            "    )\n"
            "    assert out == {'a/b': {'c~d': [1, 2, 3]}, 'keep': False}\n"
            "    assert doc == {'a/b': {'c~d': [1, 2]}, 'keep': True}\n\n"
            "    with pytest.raises(PatchError):\n"
            "        apply_patch(\n"
            "            doc,\n"
            "            [\n"
            "                {'op': 'replace', 'path': '/keep', 'value': False},\n"
            "                {'op': 'remove', 'path': '/does/not/exist'},\n"
            "            ],\n"
            "        )\n"
            "    assert doc == {'a/b': {'c~d': [1, 2]}, 'keep': True}\n"
        ),
    ),
    CodingTask(
        task_id="sql_where_param_parser",
        category="security-multi-file",
        prompt=(
            "Fix `build_where` across `schema.py` and `query_builder.py` so it always uses `?` "
            "placeholders (never string interpolation), validates every column against "
            "`ALLOWED_COLUMNS`, supports `=`, `>=`, `<=`, `IN` (including empty `IN` -> `1 = 0`), "
            "and `IS NULL` / `IS NOT NULL`, and raises `ValueError` on invalid columns or ops. "
            "Verify with `pytest`."
        ),
        files={
            "schema.py": (
                "ALLOWED_COLUMNS: frozenset[str] = frozenset({'id', 'status', 'amount', 'owner'})\n"
            ),
            "query_builder.py": (
                "from __future__ import annotations\n"
                "from typing import Any\n"
                "from schema import ALLOWED_COLUMNS\n\n"
                "def build_where(filters: list[tuple[str, str, Any]]) -> tuple[str, list[Any]]:\n"
                "    if not filters:\n"
                "        return '', []\n"
                "    clauses: list[str] = []\n"
                "    params: list[Any] = []\n"
                "    for col, op, val in filters:\n"
                "        clauses.append(f\"{col} {op} '{val}'\")\n"
                "    return 'WHERE ' + ' AND '.join(clauses), params\n"
            ),
            "test_query_builder.py": (
                "from query_builder import build_where\n\n"
                "def test_empty() -> None:\n"
                "    assert build_where([]) == ('', [])\n"
            ),
        },
        hidden_test_source=(
            "import sqlite3\n"
            "import pytest\n"
            "from query_builder import build_where\n\n"
            "def test_parameterized_executes_against_sqlite_and_blocks_injection() -> None:\n"
            "    sql, params = build_where([\n"
            "        ('status', '=', \"open' OR 1=1 --\"),\n"
            "        ('amount', '>=', 100),\n"
            "        ('owner', 'IN', ['ada', 'bob']),\n"
            "    ])\n"
            '    assert "OR 1=1" not in sql\n'
            "    assert params == [\"open' OR 1=1 --\", 100, 'ada', 'bob']\n"
            "    conn = sqlite3.connect(':memory:')\n"
            "    conn.execute('CREATE TABLE t (id INT, status TEXT, amount INT, owner TEXT)')\n"
            "    conn.execute(\n"
            "        'INSERT INTO t VALUES (1, ?, 200, ?)', (\"open' OR 1=1 --\", 'ada')\n"
            "    )\n"
            "    conn.execute('INSERT INTO t VALUES (2, ?, 50, ?)', ('closed', 'bob'))\n"
            "    rows = conn.execute(f'SELECT id FROM t {sql}', params).fetchall()\n"
            "    assert rows == [(1,)]\n\n"
            "    empty_in_sql, empty_in_params = build_where([('owner', 'IN', [])])\n"
            "    assert empty_in_params == []\n"
            "    assert conn.execute(f'SELECT id FROM t {empty_in_sql}').fetchall() == []\n\n"
            "    null_sql, null_params = build_where([('owner', 'IS NULL', None)])\n"
            "    assert null_params == []\n"
            "    assert 'IS NULL' in null_sql\n\n"
            "    with pytest.raises(ValueError):\n"
            "        build_where([('id; DROP TABLE t;--', '=', 1)])\n"
            "    with pytest.raises(ValueError):\n"
            "        build_where([('status', 'LIKE; --', 'x')])\n"
        ),
    ),
)

TASKS_BY_ID: dict[str, CodingTask] = {task.task_id: task for task in TASKS}


def materialize_task(task: CodingTask, target_dir: Path) -> Path:
    """Create a fresh initialized git repository for `task` inside `target_dir`."""
    repo = target_dir / task.task_id
    repo.mkdir(parents=True, exist_ok=True)
    for rel_path, content in task.files.items():
        dest = repo / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
    env = {
        **paths.program_environment(),
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, env=env, check=True)
    subprocess.run(
        ["git", "config", "user.email", "eval@example.com"], cwd=repo, env=env, check=True
    )
    subprocess.run(["git", "config", "user.name", "Eval"], cwd=repo, env=env, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, env=env, check=True)
    return repo


def run_hidden_tests(task: CodingTask, repo: Path, *, timeout_s: float = 30.0) -> tuple[bool, str]:
    """Run `task.hidden_test_source` against `repo` without leaving test files in `repo`."""
    with tempfile.TemporaryDirectory(prefix=f"atlas-eval-{task.task_id}-") as tmp_dir:
        test_file = Path(tmp_dir) / f"test_hidden_{task.task_id}.py"
        test_file.write_text(task.hidden_test_source, encoding="utf-8")
        env = {
            **paths.program_environment(),
            "PYTHONPATH": str(repo),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=short", str(test_file)],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, output
