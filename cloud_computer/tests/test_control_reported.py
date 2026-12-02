"""Who holds a task's mouse and keyboard changes only by Take over and Hand back, and where the
service takes it for the user by itself (a demonstration starting, a recording pausing) the answer
of the call says who holds it now, so the engine hears it at once
(.scratch/state-machines/issues/14-cloud-computer-state.md)."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from cloud_computer.browsers import Browsers, OwnedBrowser
from cloud_computer.contracts import ControlState, RecordingStatusRequest
from cloud_computer.teaching import Teaching

if TYPE_CHECKING:
    from cloud_computer.computer import Computer
    from cloud_computer.workspaces import Workspaces

TASK = "task-a"
# The cloud computer's own word for the user.
USER = "rep"  # allow-word: rep - the cloud computer's word


def _browsers(data: Path) -> Browsers:
    return Browsers(
        data,
        headless=True,
        chrome=None,
        give_up_after=1.0,
        wait_for_turn=1.0,
        holder_quiet_after=1.0,
        parked_for=1.0,
    )


def test_a_demonstrations_answer_says_the_user_holds_its_task(tmp_path: Path) -> None:
    from cloud_computer.contracts import TeachingRequest

    browsers = _browsers(tmp_path)
    teaching = Teaching(tmp_path, browsers, lambda: tmp_path / "home")
    folder = teaching._folder("demo")  # pyright: ignore[reportPrivateUsage] - the test puts a recording where teaching keeps it
    folder.mkdir(mode=0o700)
    (folder / "state.json").write_text(
        json.dumps(
            {
                "task_id": TASK,
                "epoch": 1,
                "status": "captured",
                "partial": False,
                "detail": None,
                "session": None,
            }
        )
    )
    # A demonstration starting gives the screen to the user, as `Teaching.start` does.
    asyncio.run(browsers.control(TASK).take_over_safely())

    answer = teaching.status(TeachingRequest(id="demo", task_id=TASK, epoch=1))

    assert answer.control == ControlState(holder=USER, epoch=1)


def test_a_recordings_answer_says_who_holds_its_task(tmp_path: Path) -> None:
    from cloud_computer.captures import Captures

    browsers = _browsers(tmp_path)
    captures = Captures(tmp_path, browsers, cast("Computer", None), cast("Workspaces", None))
    captures._save(  # pyright: ignore[reportPrivateUsage] - the test puts a recording where captures keep it
        "rec-1",
        (
            {
                "task_id": TASK,
                "folder": None,
                "status": "partial",
                "path": None,
                "size": 0,
                "digest": None,
                "partial": True,
                "detail": "Capture paused until safe explicit Hand back.",
                "frames": 3,
            }
        ),
    )
    # A frame refused mid-recording gives the screen to the user, as `Captures` does.
    asyncio.run(browsers.control(TASK).take_over_safely())

    answer = captures.status(
        RecordingStatusRequest(
            session_id="chat", trigger="chat", task_id=TASK, recording_id="rec-1"
        )
    )

    assert answer.control == ControlState(holder=USER, epoch=1)


def test_forgetting_a_task_leaves_who_holds_it_as_it_was(tmp_path: Path) -> None:
    browsers = _browsers(tmp_path)
    closed: list[str] = []

    async def close() -> None:
        closed.append(TASK)

    async def forget() -> None:
        browsers._owned[TASK] = OwnedBrowser(  # pyright: ignore[reportPrivateUsage] - a browser without Chrome, for the task to forget
            task_id=TASK,
            browser=cast("Any", SimpleNamespace(close=close)),
            control=browsers.control(TASK),
            turns=cast("Any", None),
            mutex=asyncio.Lock(),
            used=0.0,
        )
        await browsers.forget(TASK)

    asyncio.run(forget())

    assert closed == [TASK]
    # Read again from what the service keeps, as after a restart.
    assert _browsers(tmp_path).control(TASK).holder == "atlas"
