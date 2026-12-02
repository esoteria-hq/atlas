"""Sign-ins made in task profiles before saved sign-ins are carried into the store once."""

import asyncio
import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer import browser_sign_ins
from cloud_computer.chrome import Chrome
from tests.conftest import service_on


def _as(task: str) -> dict[str, str]:
    return {"session_id": task, "task_id": task, "trigger": "chat"}


def _open(service: TestClient, task: str, url: str) -> str:
    opened = service.post("/browser/navigate", json={**_as(task), "url": url})
    assert opened.status_code == 200, opened.text
    return str(opened.json()["snapshot"])


def _old_task_signs_in(data_dir: Path, task: str, url: str) -> None:
    """A task's own profile as a release before saved sign-ins left it: signed in at `url`,
    with Chrome closed and nothing in the store."""
    profile = data_dir / "tasks" / hashlib.sha256(task.encode()).hexdigest() / "browser-profile"
    asyncio.run(_sign_in(profile, url))


async def _sign_in(profile: Path, url: str) -> None:
    chrome = Chrome(profile, headless=True)
    await chrome.start()
    try:
        client = CDPClient(chrome.browser_socket)
        await client.start()
        try:
            target = await client.send.Target.createTarget(params={"url": url})
            attached = await client.send.Target.attachToTarget(
                params={"targetId": target["targetId"], "flatten": True}
            )
            async with asyncio.timeout(60):
                while True:
                    shown = await client.send.Runtime.evaluate(
                        params={"expression": "document.body ? document.body.innerText : ''"},
                        session_id=attached["sessionId"],
                    )
                    if "Token: signed in" in str(shown["result"].get("value", "")):
                        return
                    await asyncio.sleep(0.05)
        finally:
            await client.stop()
    finally:
        await chrome.close()


def _carried_over(data_dir: Path) -> bytes:
    """Wait for the service to finish carrying over; answer the store as it left it."""
    marker = data_dir / "sign-ins" / "carried-over"
    deadline = time.monotonic() + 60
    while not marker.exists():
        assert time.monotonic() < deadline, "Carrying over old sign-ins never finished."
        time.sleep(0.05)
    return (data_dir / "sign-ins" / "sign-ins.json").read_bytes()


def test_sign_ins_in_old_task_profiles_are_carried_over_the_newest_per_site_winning(
    data_dir: Path, pages: str
) -> None:
    other_site = pages.replace("127.0.0.1", "localhost")
    _old_task_signs_in(data_dir, "earlier", f"{pages}/old-sign-in.html?as=Lee")
    time.sleep(1.1)
    _old_task_signs_in(data_dir, "later", f"{pages}/old-sign-in.html?as=Dana")
    _old_task_signs_in(data_dir, "elsewhere", f"{other_site}/old-sign-in.html?as=Kim")

    with service_on(data_dir, give_up_after=25) as service:
        new = _open(service, "new", f"{pages}/old-sign-in.html")
        new_elsewhere = _open(service, "new", f"{other_site}/old-sign-in.html")
        earlier = _open(service, "earlier", f"{pages}/old-sign-in.html")

    assert "Cookie: signed in as Dana" in new and "Token: signed in as Dana" in new, new
    assert "Cookie: signed in as Kim" in new_elsewhere, new_elsewhere
    assert "Token: signed in as Kim" in new_elsewhere, new_elsewhere
    assert "Cookie: signed in as Dana" in earlier and "Token: signed in as Dana" in earlier, earlier


def test_carrying_over_finishes_after_an_interruption_and_running_again_changes_nothing(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_site = pages.replace("127.0.0.1", "localhost")
    _old_task_signs_in(data_dir, "first", f"{pages}/old-sign-in.html?as=Dana")
    _old_task_signs_in(data_dir, "second", f"{other_site}/old-sign-in.html?as=Kim")
    start = Chrome.start
    stalled = threading.Event()
    starts = 0

    async def stalls_on_the_second_profile(chrome: Chrome) -> str:
        nonlocal starts
        starts += 1
        if starts == 2:
            stalled.set()
            await asyncio.Event().wait()
        return await start(chrome)

    monkeypatch.setattr(Chrome, "start", stalls_on_the_second_profile)
    with service_on(data_dir, give_up_after=25):
        assert stalled.wait(60), "Carrying over never reached the second profile."
    monkeypatch.undo()
    assert not (data_dir / "sign-ins" / "carried-over").exists()

    with service_on(data_dir, give_up_after=25):
        finished = _carried_over(data_dir)
    (data_dir / "sign-ins" / "carried-over").unlink()
    with service_on(data_dir, give_up_after=25):
        again = _carried_over(data_dir)

    assert again == finished
    with service_on(data_dir, give_up_after=25) as service:
        here = _open(service, "new", f"{pages}/old-sign-in.html")
        elsewhere = _open(service, "new", f"{other_site}/old-sign-in.html")
    assert "Cookie: signed in as Dana" in here and "Token: signed in as Dana" in here, here
    assert "Cookie: signed in as Kim" in elsewhere and "Token: signed in as Kim" in elsewhere


def test_a_profile_that_cant_be_read_is_skipped_and_the_others_are_carried_over(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    other_site = pages.replace("127.0.0.1", "localhost")
    _old_task_signs_in(data_dir, "unreadable", f"{pages}/old-sign-in.html?as=Lee")
    _old_task_signs_in(data_dir, "readable", f"{other_site}/old-sign-in.html?as=Kim")
    # Profiles are read in their folders' order, one Chrome each.
    order = sorted(
        ["unreadable", "readable"], key=lambda task: hashlib.sha256(task.encode()).hexdigest()
    )
    failing = order.index("unreadable") + 1
    start = Chrome.start
    starts = 0

    async def fails_on_one_profile(chrome: Chrome) -> str:
        nonlocal starts
        starts += 1
        if starts == failing:
            raise RuntimeError("Chrome didn't start.")
        return await start(chrome)

    monkeypatch.setattr(Chrome, "start", fails_on_one_profile)
    with service_on(data_dir, give_up_after=25) as service:
        _carried_over(data_dir)
        carried = _open(service, "new", f"{other_site}/old-sign-in.html")
        skipped = _open(service, "new", f"{pages}/old-sign-in.html")

    assert "Cookie: signed in as Kim" in carried and "Token: signed in as Kim" in carried, carried
    assert "Cookie: signed out" in skipped and "Token: signed out" in skipped, skipped


def test_browsers_wait_for_a_long_carry_over_only_so_long(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _old_task_signs_in(data_dir, "old", f"{pages}/old-sign-in.html?as=Dana")
    start = Chrome.start
    stalled = threading.Event()
    starts = 0

    async def stalls_carrying_over(chrome: Chrome) -> str:
        nonlocal starts
        starts += 1
        if starts == 1:
            stalled.set()
            await asyncio.Event().wait()
        return await start(chrome)

    monkeypatch.setattr(Chrome, "start", stalls_carrying_over)
    monkeypatch.setattr(browser_sign_ins, "_CARRY_OVER_WAIT_SECONDS", 1.0)
    with service_on(data_dir, give_up_after=25) as service, ThreadPoolExecutor(1) as pool:
        assert stalled.wait(60), "Carrying over never started."
        opening = pool.submit(_open, service, "new", f"{pages}/old-sign-in.html")
        opened = opening.result(timeout=60)

    assert "Cookie: signed out" in opened, opened
