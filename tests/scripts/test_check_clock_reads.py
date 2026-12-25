"""`scripts/check_clock_reads.py`: a read of a clock no test can move fails in the engine with the
handed clock named as the fix, one that says why on its line or the line above passes, and an
allowance that allows no read, or says no why, fails."""

from pathlib import Path

import pytest
from check_clock_reads import WORTH_READING, allowances, problems, reads


def _engine(root: Path, rel: str, source: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)


def test_every_real_clock_read_in_the_engine_says_why_today() -> None:
    assert problems() == []


def test_the_mail_read_back_pacing_gmails_quota_on_the_event_loops_clock_fails(
    tmp_path: Path,
) -> None:
    _engine(
        tmp_path,
        "atlas/api/rolodex_envelopes.py",
        "import asyncio\n\n"
        "class EnvelopeReader:\n"
        "    async def _step(self, reach, part):\n"
        "        loop = asyncio.get_running_loop()\n"
        "        if loop.time() < self._next.get(part, 0.0):\n"
        "            return\n"
        "        read_count = await self._mail(reach)\n"
        "        self._next[part] = loop.time() + read_count * 60 / 600\n",
    )

    found = problems(tmp_path)

    assert [problem.split(": ")[0] for problem in found] == [
        "atlas/api/rolodex_envelopes.py:6",
        "atlas/api/rolodex_envelopes.py:9",
    ]
    assert "loop.time reads a clock no test can move" in found[0]
    assert "`clock.sleep_until(moment)`" in found[0]
    assert "`# real clock: a timeout`" in found[0]


def test_each_clock_no_test_can_move_is_found_and_a_datetimes_time_is_not() -> None:
    source = (
        "import asyncio\n"
        "import time\n"
        "import time as clock\n"
        "from time import perf_counter\n"
        "from asyncio import get_running_loop\n"
        "class Watch:\n"
        "    def __init__(self):\n"
        "        self._ticks = asyncio.get_running_loop()\n"
        "    def due(self, when):\n"
        "        return when.time(), self._ticks.time()\n"
        "def paced(loop):\n"
        "    started = time.monotonic_ns()\n"
        "    loop.call_later(1, paced)\n"
        "    get_running_loop().call_at(started, paced)\n"
        "    return get_running_loop().time(), loop.time\n"
    )

    assert [(first, what) for first, _, what in reads(source)] == [
        (3, "import time as clock"),
        (4, "from time import perf_counter"),
        (10, "self._ticks.time"),
        (12, "time.monotonic_ns"),
        (13, "loop.call_later"),
        (14, "get_running_loop().call_at"),
        (15, "get_running_loop().time"),
        (15, "loop.time"),
    ]


def test_a_read_that_says_why_on_its_line_or_the_line_above_passes(tmp_path: Path) -> None:
    _engine(
        tmp_path,
        "atlas/tools/shell.py",
        "import time\n"
        "def wait(seconds):\n"
        "    deadline = time.monotonic() + seconds  # real clock: the command's time limit\n"
        "    # real clock: the command's time limit, which the model set\n"
        "    # for this one command\n"
        "    while time.monotonic() < deadline:\n"
        "        pass\n",
    )

    assert problems(tmp_path) == []


def test_an_allowance_that_allows_no_read_or_says_no_why_fails(tmp_path: Path) -> None:
    _engine(
        tmp_path,
        "atlas/api/brief_chat.py",
        "import time\n"
        "def wait(clock):\n"
        "    until = clock() + 60  # real clock: a time limit on the brief\n"
        "    while time.monotonic() < until:  # real clock:\n"
        "        pass\n",
    )

    assert problems(tmp_path) == [
        "atlas/api/brief_chat.py:3: `# real clock:` allows no read of a real clock, on its line "
        "or the line after it: remove it",
        "atlas/api/brief_chat.py:4: `# real clock:` says no why: say what the read measures, a "
        "timeout, a duration, a log's timestamp or a cache's freshness",
    ]


@pytest.mark.parametrize(
    "source",
    [
        "import time as clock\n",
        "import time \\\n    as clock\n",
        "from time import perf_counter_ns\n",
        "import time\nat = time.monotonic()\n",
        "def due(loop):\n    return loop.time()\n",
        "def due(loop):\n    return loop. \\\n        time()\n",
        "def due(loop, late):\n    loop.call_at(1, late)\n",
        "x = 1  # real clock: nothing here reads one\n",
    ],
)
def test_a_module_with_anything_to_report_is_never_passed_over(source: str) -> None:
    assert reads(source) or allowances(source)
    assert WORTH_READING.search(source)
