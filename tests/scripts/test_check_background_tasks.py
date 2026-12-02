"""`scripts/check_background_tasks.py`: a task started in the engine outside its owners fails with
the fix named, an owner or a listed exception passes, and an exception whose call is gone fails."""

from pathlib import Path

import check_background_tasks
import pytest
from check_background_tasks import problems, starts


def _engine(root: Path, rel: str, source: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)


def test_the_engine_starts_every_task_through_its_owner_today() -> None:
    assert problems() == []


def test_a_bare_task_names_its_function_and_the_owner_to_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_background_tasks, "EXCEPTIONS", {})
    # The shape the meetings' transcripts had before they went through the owner.
    _engine(
        tmp_path,
        "atlas/api/recordings.py",
        "import asyncio\n\n"
        "class RecordingProcessor:\n"
        "    def start(self, recording_id):\n"
        "        asyncio.create_task(self._transcribe(recording_id))\n",
    )

    [problem] = problems(tmp_path)

    assert problem.startswith(
        "atlas/api/recordings.py:5: RecordingProcessor.start starts a task with create_task"
    )
    assert "OneOffTasks.spawn(kind, work)" in problem


def test_each_way_of_starting_a_task_is_found_by_where_it_is() -> None:
    source = (
        "import asyncio\n"
        "def outer():\n"
        "    def inner():\n"
        "        asyncio.get_running_loop().create_task(work())\n"
        "    asyncio.ensure_future(work())\n"
        "async def grouped():\n"
        "    async with asyncio.TaskGroup() as group:\n"
        "        pass\n"
    )

    assert starts(source) == [
        (4, "outer.<locals>.inner", "create_task"),
        (5, "outer", "ensure_future"),
        (7, "grouped", "TaskGroup"),
    ]


def test_an_exception_whose_task_is_gone_must_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        check_background_tasks, "EXCEPTIONS", {("atlas/api/ws.py", "_write"): (1, "a pump")}
    )
    _engine(tmp_path, "atlas/api/ws.py", "async def _write():\n    pass\n")

    assert problems(tmp_path) == [
        "scripts/check_background_tasks.py: EXCEPTIONS lists atlas/api/ws.py's _write, which no "
        "longer starts a task: remove it"
    ]


def test_an_import_renaming_a_way_to_start_a_task_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_background_tasks, "EXCEPTIONS", {})
    # Under a name of its own, each start would read as any other call.
    _engine(
        tmp_path,
        "atlas/api/recordings.py",
        "from asyncio import create_task as begin\n\n"
        "def start(recording_id):\n"
        "    begin(transcribe(recording_id))\n",
    )

    [problem] = problems(tmp_path)

    assert problem.startswith("atlas/api/recordings.py:1: <module> imports create_task as begin")
    assert "by its own name" in problem


def test_a_second_task_started_in_an_excused_function_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        check_background_tasks, "EXCEPTIONS", {("atlas/api/ws.py", "_write"): (1, "a pump")}
    )
    _engine(
        tmp_path,
        "atlas/api/ws.py",
        "import asyncio\n\n"
        "async def _write():\n"
        "    asyncio.create_task(pump())\n"
        "    asyncio.create_task(transcribe())\n",
    )

    [problem] = problems(tmp_path)

    assert problem.startswith(
        "atlas/api/ws.py:5: _write starts 2 tasks, and EXCEPTIONS excuses 1 (a pump)"
    )
    assert "OneOffTasks.spawn(kind, work)" in problem
