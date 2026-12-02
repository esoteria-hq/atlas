"""Teaching admission is explicit, bounded and refuses unverifiable displays."""

from pathlib import Path
from typing import TYPE_CHECKING, cast

from fastapi.testclient import TestClient

if TYPE_CHECKING:
    import pytest

    from cloud_computer.browser_startup import ReadySession
    from cloud_computer.browsers import Browsers, OwnedBrowser
    from cloud_computer.contracts import TeachingCapture
    from cloud_computer.teaching import Teaching

# A task the user is demonstrating, and the cloud computer's own word for the user.
TASK = "teach"
USER = "rep"  # allow-word: rep - the cloud computer's word


def test_teaching_requires_a_task_owned_graphical_display(service: TestClient) -> None:
    service.post(
        "/tasks/claim",
        json={"session_id": "teach-session", "trigger": "chat", "task_id": "teach", "epoch": 1},
    )
    answer = service.post(
        "/screen/teaching/start", json={"id": "demo", "task_id": "teach", "epoch": 1}
    )
    assert answer.status_code == 400
    assert "display" in answer.json()["error"]
    assert service.get("/screen/control?task_id=teach").json()["holder"] == "atlas"


def test_teaching_is_bounded_and_ordinary_takeover_is_private(service: TestClient) -> None:
    rejected = service.post(
        "/screen/teaching/start",
        json={"id": "demo", "task_id": "teach", "epoch": 1, "seconds": 601},
    )
    assert rejected.status_code == 422
    service.post("/screen/take-over", json={"task_id": "teach"})
    missing = service.post(
        "/screen/teaching/status", json={"id": "demo", "task_id": "teach", "epoch": 1}
    )
    assert missing.status_code == 404


def _teaching(tmp_path: Path) -> "Teaching":
    from cloud_computer.teaching import Teaching

    home = tmp_path / "home"
    home.mkdir()
    return Teaching(tmp_path, browsers=cast("Browsers", None), home=lambda: home)


def _finished(teaching: "Teaching", identity: str, *, playable: bool) -> dict[str, object]:
    """A recording `identity` ended, its video playable or not."""
    from cloud_computer.teaching import VIDEO

    folder = teaching._folder(identity)  # pyright: ignore[reportPrivateUsage] - the test reads where teaching keeps what it learned
    folder.mkdir(mode=0o700)
    (folder / VIDEO).write_bytes(b"\x00\x00\x00\x18ftypmp42")
    return {
        "task_id": "teach",
        "epoch": 1,
        "status": "captured",
        "partial": False,
        "detail": None,
        "started_at": 1_780_000_000.0,
        "deadline": 1_780_000_600.0,
        "pages": [],
        "session": None,
        "playable": playable,
    }


def test_only_a_playable_recording_is_published(tmp_path: Path) -> None:
    teaching = _teaching(tmp_path)
    broken = _finished(teaching, "broken", playable=False)
    whole = _finished(teaching, "whole", playable=True)

    teaching._publish("broken", broken)  # pyright: ignore[reportPrivateUsage] - the test publishes directly to set up what it reads
    teaching._publish("whole", whole)  # pyright: ignore[reportPrivateUsage] - the test publishes directly to set up what it reads

    assert broken["session"] is None
    assert isinstance(whole["session"], str)
    assert (tmp_path / "home" / str(whole["session"]).removeprefix("~/") / "demo.mp4").exists()


def test_a_recording_says_it_ended_at_its_limit_only_once_the_limit_passed() -> None:
    from cloud_computer.teaching import how_it_ended

    assert how_it_ended(deadline=600.0, now=600.4) == {
        "status": "captured",
        "partial": False,
        "detail": "Recording finished at its time limit.",
    }
    assert how_it_ended(deadline=600.0, now=180.0) == {
        "status": "captured",
        "partial": True,
        "detail": "The recording stopped by itself.",
    }


def test_wrapping_up_a_recording_runs_to_its_end_even_when_stop_cancels_it() -> None:
    import asyncio

    from cloud_computer.teaching import to_the_end

    steps: list[str] = []

    async def wrap_up() -> None:
        await asyncio.sleep(0.05)
        steps.append("saved")

    async def recording() -> None:
        await to_the_end(wrap_up())

    async def stop_during_wrap_up() -> bool:
        job = asyncio.create_task(recording())
        await asyncio.sleep(0.01)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        return job.cancelled()

    cancelled = asyncio.run(stop_during_wrap_up())

    assert steps == ["saved"]
    assert cancelled


def test_a_full_disk_refuses_teaching_before_it_takes_the_screen(
    tmp_path: Path, monkeypatch: "pytest.MonkeyPatch"
) -> None:
    import asyncio
    from types import SimpleNamespace

    import pytest as pytest_

    from cloud_computer.files import FileRefusal
    from cloud_computer.storage import Storage

    teaching = _teaching(tmp_path)

    def full(_storage: Storage, size: int = 0) -> None:
        raise FileRefusal("Cloud storage is full or at its free-space reserve. Saved files remain.")

    monkeypatch.setattr(Storage, "admit", full)
    owner = SimpleNamespace(
        mutex=asyncio.Lock(), display=object(), control=SimpleNamespace(holder="atlas")
    )

    admitted = teaching._admit(cast("OwnedBrowser", owner))  # pyright: ignore[reportPrivateUsage] - the test checks admission alone
    with pytest_.raises(FileRefusal, match="storage is full"):
        asyncio.run(admitted)


def _with_browsers(tmp_path: Path) -> "tuple[Browsers, Teaching]":
    """Teaching beside the task's control, as the service builds both from its data folder at
    start; built again on the same folder, it is the service after a restart."""
    from cloud_computer.browsers import Browsers
    from cloud_computer.teaching import Teaching

    browsers = Browsers(
        tmp_path,
        headless=True,
        chrome=None,
        give_up_after=1.0,
        wait_for_turn=1.0,
        holder_quiet_after=1.0,
        parked_for=1.0,
    )
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return browsers, Teaching(tmp_path, browsers, lambda: home)


def _recording(teaching: "Teaching", browsers: "Browsers", identity: str = "demo") -> Path:
    """A demonstration of TASK still recording, the user given the task as its start gives it,
    its video under way; its folder."""
    import asyncio
    import json

    from cloud_computer.teaching import VIDEO

    control = browsers.control(TASK)
    asyncio.run(control.take_over_safely())
    folder = teaching._folder(identity)  # pyright: ignore[reportPrivateUsage] - the test puts a recording where teaching keeps it
    folder.mkdir(mode=0o700)
    (folder / VIDEO).write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (folder / "state.json").write_text(
        json.dumps(
            {
                "task_id": TASK,
                "epoch": 1,
                "control_epoch": control.epoch,
                "status": "recording",
                "partial": False,
                "detail": None,
                "started_at": 1_780_000_000.0,
                "deadline": 1_780_000_600.0,
                "pages": [{"at": 1.0, "tab": 1, "url": "https://example.com/", "title": "Ex"}],
                "session": None,
            }
        )
    )
    return folder


async def _recorder(folder: Path) -> None:
    """Stands in for the running recorder: cancelled, it saves the recording cut off and
    playable, as `Teaching._record` does when the service stops it."""
    import asyncio
    import json

    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        state = folder / "state.json"
        record = json.loads(state.read_text())
        record.update(
            status="captured",
            partial=True,
            playable=True,
            detail="Recording was interrupted; review the missing steps.",
        )
        state.write_text(json.dumps(record))
        raise


def _status(teaching: "Teaching") -> "TeachingCapture":
    from cloud_computer.contracts import TeachingRequest

    return teaching.status(TeachingRequest(id="demo", task_id=TASK, epoch=1))


def test_a_demonstration_still_recording_as_the_service_stops_is_dropped_and_atlas_holds_its_task(
    tmp_path: Path,
) -> None:
    import asyncio

    browsers, teaching = _with_browsers(tmp_path)
    folder = _recording(teaching, browsers)

    async def stop_the_service() -> None:
        teaching._jobs["demo"] = asyncio.create_task(_recorder(folder))  # pyright: ignore[reportPrivateUsage] - the recorder needs a display the test has none of
        await asyncio.sleep(0)
        await teaching.close()

    asyncio.run(stop_the_service())
    _, restarted = _with_browsers(tmp_path)

    answer = _status(restarted)
    assert answer.status == "cancelled", answer
    assert answer.session is None
    assert answer.control is not None and answer.control.holder == "atlas", answer.control
    assert sorted(p.name for p in folder.iterdir()) == ["state.json"]


def test_a_demonstration_a_crash_left_recording_is_dropped_at_start_and_atlas_holds_its_task(
    tmp_path: Path,
) -> None:
    browsers, teaching = _with_browsers(tmp_path)
    folder = _recording(teaching, browsers)

    after_crash, restarted = _with_browsers(tmp_path)

    assert after_crash.control(TASK).holder == "atlas"
    assert _status(restarted).status == "cancelled"
    assert sorted(p.name for p in folder.iterdir()) == ["state.json"]


def test_a_take_over_the_user_pressed_during_a_demonstration_outlasts_the_restart(
    tmp_path: Path,
) -> None:
    import asyncio

    browsers, teaching = _with_browsers(tmp_path)
    _recording(teaching, browsers)
    control = browsers.control(TASK)
    # The user's own Hand back, then their own Take over, before the recorder noticed either.
    asyncio.run(control.hand_back_safely())
    asyncio.run(control.take_over_safely())

    after_crash, restarted = _with_browsers(tmp_path)

    assert _status(restarted).status == "cancelled"
    assert after_crash.control(TASK).holder == USER


def _discarded_while_recording(
    teaching: "Teaching", folder: Path, *, give_back: bool = False
) -> None:
    """Deletes the demonstration still recording at `folder`, its recorder running: the user's
    Discard, or with `give_back` the engine's restart dropping the one it cut off."""
    import asyncio

    from cloud_computer.contracts import TeachingRequest

    request = TeachingRequest(id="demo", task_id=TASK, epoch=1)

    async def discard() -> None:
        teaching._jobs["demo"] = asyncio.create_task(_recorder(folder))  # pyright: ignore[reportPrivateUsage] - the recorder needs a display the test has none of
        await asyncio.sleep(0)
        await (teaching.delete(request, give_back=True) if give_back else teaching.delete(request))

    asyncio.run(discard())


def test_discarding_a_demonstration_still_recording_deletes_it_and_the_user_keeps_its_task(
    tmp_path: Path,
) -> None:
    browsers, teaching = _with_browsers(tmp_path)
    folder = _recording(teaching, browsers)
    epoch = browsers.control(TASK).epoch
    assert browsers.control(TASK).holder == USER
    assert sorted(p.name for p in folder.iterdir()) == ["demo.mp4", "state.json"]

    _discarded_while_recording(teaching, folder)

    assert _status(teaching).status == "cancelled"
    assert sorted(p.name for p in folder.iterdir()) == ["state.json"]
    # As Grok Bot's Discard: the user keeps the Screen until their Hand back.
    after = browsers.control(TASK)
    assert (after.holder, after.epoch) == (USER, epoch)
    assert _with_browsers(tmp_path)[0].control(TASK).holder == USER


def test_the_engines_restart_dropping_a_demonstration_still_recording_gives_atlas_its_task(
    tmp_path: Path,
) -> None:
    browsers, teaching = _with_browsers(tmp_path)
    folder = _recording(teaching, browsers)

    _discarded_while_recording(teaching, folder, give_back=True)

    assert _status(teaching).status == "cancelled"
    assert sorted(p.name for p in folder.iterdir()) == ["state.json"]
    assert browsers.control(TASK).holder == "atlas"


def test_deleting_a_finished_demonstration_leaves_the_user_holding_its_task(
    tmp_path: Path,
) -> None:
    import asyncio
    import json

    from cloud_computer.contracts import TeachingRequest

    browsers, teaching = _with_browsers(tmp_path)
    folder = _recording(teaching, browsers)
    state = folder / "state.json"
    # Stop recording ended it; the user keeps the task until their Hand back.
    state.write_text(json.dumps({**json.loads(state.read_text()), "status": "captured"}))

    asyncio.run(teaching.delete(TeachingRequest(id="demo", task_id=TASK, epoch=1)))

    assert _status(teaching).status == "cancelled"
    assert browsers.control(TASK).holder == USER


def test_a_demonstration_gives_the_user_the_fields_atlas_privately_filled(
    tmp_path: Path, monkeypatch: "pytest.MonkeyPatch"
) -> None:
    """As at Take over: a password the user types over Atlas's fill during the demonstration is
    never admitted as Atlas's own, even once the engine's restart gives the task back unchecked."""
    import asyncio
    from collections.abc import AsyncGenerator
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from pydantic import SecretStr

    from cloud_computer.browser import Browser
    from cloud_computer.contracts import TeachingRequest
    from cloud_computer.held_fills import HeldFills
    from cloud_computer.screen import Control
    from cloud_computer.storage import Storage
    from cloud_computer.teaching import Teaching

    async def no_dialog_to_stop() -> None:
        return None

    async def recorder_stands_in(_teaching: Teaching, _request: TeachingRequest) -> None:
        return None

    def room_to_record(_storage: Storage, size: int = 0) -> None:
        return None

    def lease_held(_task_id: str, _epoch: int) -> None:
        return None

    def the_control(_task_id: str | None) -> Control:
        return control

    browser = Browser(tmp_path / "browser", headless=True)
    held = HeldFills()
    browser._session = cast(  # pyright: ignore[reportPrivateUsage] - a Chrome session stood in for: the test has no display to record
        "ReadySession",
        SimpleNamespace(held_fills=held, dialogs=SimpleNamespace(suspend=no_dialog_to_stop)),
    )
    held.filled("sign-in-page", 7, SecretStr("atlas-filled-4417"))
    control = Control(state_file=tmp_path / "control.json")
    owner = SimpleNamespace(
        mutex=asyncio.Lock(), display=object(), control=control, browser=browser
    )

    @asynccontextmanager
    async def select(_task_id: str, **_: object) -> AsyncGenerator[SimpleNamespace]:
        yield owner

    browsers = SimpleNamespace(
        leases=SimpleNamespace(validate=lease_held), select=select, control=the_control
    )
    monkeypatch.setattr(Storage, "admit", room_to_record)
    monkeypatch.setattr(Teaching, "_record", recorder_stands_in)
    home = tmp_path / "home"
    home.mkdir()
    teaching = Teaching(tmp_path, cast("Browsers", browsers), lambda: home)
    request = TeachingRequest(id="demo", task_id=TASK, epoch=1)

    async def demonstrate_then_restart() -> None:
        await teaching.start(request)
        await teaching.delete(request, give_back=True)

    asyncio.run(demonstrate_then_restart())

    assert control.holder == "atlas"
    assert held.owned("sign-in-page") == frozenset()
    assert held.values() == {"atlas-filled-4417"}
