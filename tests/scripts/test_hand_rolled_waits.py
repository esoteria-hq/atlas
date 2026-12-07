"""A change adds no test wait of its own beside `until` in `tests/waits.py`."""

import textwrap
from pathlib import Path

from hand_rolled_waits import problems


def test_a_new_local_until_is_refused_with_the_fix(tmp_path: Path) -> None:
    added = {
        "tests/api/test_rounds.py": [
            (65, "def wait_until(holds: Callable[[], bool]) -> None:"),
            (66, "    deadline = time.monotonic() + HANG_GUARD"),
        ],
        "tests/api/test_chat_approval_cards.py": [
            (308, "def _until(check: Callable[[], bool]) -> None:")
        ],
        "tests/api/test_google_events.py": [
            (568, "    def until(path: str, count: int) -> list[Any]:")
        ],
        "tests/api/proactive_cases_notices.py": [(341, "    deadline = monotonic() + HANG_GUARD")],
    }

    found = problems(tmp_path, added)

    assert [each.split(": ")[0] for each in found] == [
        "tests/api/test_rounds.py:65",
        "tests/api/test_rounds.py:66",
        "tests/api/test_chat_approval_cards.py:308",
        "tests/api/test_google_events.py:568",
        "tests/api/proactive_cases_notices.py:341",
    ]
    assert "a local `wait_until`" in found[0]
    assert all("call until(lambda: ...) from tests/waits.py" in each for each in found)


def test_the_shared_wait_and_its_callers_pass(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path, {"tests/waits.py": [(15, "def until(check: Callable[[], Any]) -> Any:")]}
        )
        == []
    )
    assert (
        problems(
            tmp_path, {"tests/waits.py": [(17, "    deadline = time.monotonic() + HANG_GUARD")]}
        )
        == []
    )
    assert (
        problems(
            tmp_path,
            {
                "tests/api/test_rounds.py": [
                    (73, "    until(lambda: len(openings(fake)) >= count)"),
                    (80, "def updates_until_settled(rpc: Rpc) -> list[Json]:"),
                    (90, "    window = time.monotonic() + 0.3"),
                ]
            },
        )
        == []
    )


def test_an_async_wait_and_code_outside_the_tests_pass(tmp_path: Path) -> None:
    assert (
        problems(
            tmp_path,
            {
                "tests/api/test_engine_work.py": [
                    (30, "async def _until(check: Callable[[], bool]) -> None:"),
                    (31, "    deadline = asyncio.get_running_loop().time() + HANG_GUARD"),
                ],
                "atlas/scheduler.py": [(9, "def until(when: float) -> float:")],
            },
        )
        == []
    )


def test_a_deadline_inside_an_async_function_passes_and_one_beside_it_is_refused(
    tmp_path: Path,
) -> None:
    source = textwrap.dedent(
        """\
        async def _until(check):
            deadline = time.monotonic() + HANG_GUARD
            while not check():
                assert time.monotonic() < deadline
                await asyncio.sleep(0.05)


        def test_waits(check):
            deadline = time.monotonic() + HANG_GUARD
            while not check():
                assert time.monotonic() < deadline
        """
    )
    path = "tests/voice/test_deepgram_stt.py"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text(source)
    lines = source.splitlines()

    found = problems(tmp_path, {path: [(2, lines[1]), (9, lines[8])]})

    assert [each.split(": ")[0] for each in found] == [f"{path}:9"]
