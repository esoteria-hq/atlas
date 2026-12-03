"""Saved sign-ins: a site signed into in one task is signed in for every task that starts later."""

import asyncio
import logging
import stat
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from cloud_computer import browser_sign_ins
from cloud_computer.browser_startup import ReadySession
from cloud_computer.browsers import DisplayBusy
from cloud_computer.screen import Control
from cloud_computer.sign_ins import Items, SignIns
from cloud_computer.site_holds import SiteHolds
from tests.conftest import service_on
from tests.test_working_a_page import ref_of


def _as(task: str) -> dict[str, str]:
    return {"session_id": task, "task_id": task, "trigger": "chat"}


def _open(service: TestClient, task: str, url: str) -> str:
    return str(_page(service, task, url)["snapshot"])


def _page(service: TestClient, task: str, url: str) -> dict[str, object]:
    opened = service.post("/browser/navigate", json={**_as(task), "url": url})
    assert opened.status_code == 200, opened.text
    return opened.json()


def test_a_sign_in_in_one_task_opens_signed_in_in_a_task_started_later(
    service: TestClient, pages: str
) -> None:
    assert "Cookie: signed in as Dana" in _open(
        service, "first", f"{pages}/saved-sign-in.html?sign-in"
    )

    later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed in as Dana" in later, later
    assert "Token: signed in as Dana" in later, later


def test_a_sign_out_in_one_task_signs_the_others_out_when_they_next_start(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
        assert "Cookie: signed in as Dana" in _open(
            service, "second", f"{pages}/saved-sign-in.html"
        )
        assert "Cookie: signed out" in _open(
            service, "first", f"{pages}/saved-sign-in.html?sign-out"
        )

    with service_on(data_dir, give_up_after=25) as service:
        again = _open(service, "second", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed out" in again, again
    assert "Token: signed out" in again, again


def test_a_sign_out_redirecting_to_another_site_clears_the_saved_local_storage(
    service: TestClient, pages: str
) -> None:
    _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
    other_site = pages.replace("127.0.0.1", "localhost")

    _open(
        service,
        "first",
        f"{pages}/saved-sign-in.html?sign-out&next={other_site}/saved-sign-in.html",
    )
    later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed out" in later, later
    assert "Token: signed out" in later, later


def test_saved_sign_ins_outlast_a_restart_and_only_the_service_user_can_write_them(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")

    with service_on(data_dir, give_up_after=25) as service:
        later = _open(service, "after-restart", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed in as Dana" in later and "Token: signed in as Dana" in later, later
    store = data_dir / "sign-ins"
    # The service's user alone reads and writes the store: no command does.
    assert stat.S_IMODE(store.stat().st_mode) == 0o700
    assert {stat.S_IMODE(file.stat().st_mode) for file in store.iterdir()} == {0o600}


def test_a_task_signing_out_of_a_site_it_started_signed_into_stays_signed_out(
    service: TestClient, pages: str
) -> None:
    _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
    assert "Token: signed in as Dana" in _open(service, "second", f"{pages}/saved-sign-in.html")

    _open(service, "second", f"{pages}/saved-sign-in.html?sign-out")
    again = _open(service, "second", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed out" in again and "Token: signed out" in again, again


def test_a_browser_that_missed_a_newer_sign_in_never_signs_the_other_tasks_out(
    service: TestClient, pages: str
) -> None:
    _open(service, "stale", f"{pages}/saved-sign-in.html?sign-in")
    assert "Cookie: signed in as Dana" in _open(service, "fresh", f"{pages}/saved-sign-in.html")
    _open(service, "fresh", f"{pages}/saved-sign-in.html?sign-out")
    _open(service, "fresh", f"{pages}/saved-sign-in.html?sign-in")

    # The stale browser still holds the first session, which the site now ends.
    _open(service, "stale", f"{pages}/saved-sign-in.html?sign-out")
    later = _open(service, "later", f"{pages}/saved-sign-in.html")
    stale = _open(service, "stale", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed in as Dana" in later and "Token: signed in as Dana" in later, later
    # And the stale browser takes the newer sign-in.
    assert "Cookie: signed in as Dana" in stale and "Token: signed in as Dana" in stale, stale


def test_a_site_first_opened_in_a_later_tab_starts_with_the_saved_local_storage(
    data_dir: Path, pages: str
) -> None:
    other_site = pages.replace("127.0.0.1", "localhost")
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
        # Its next start reopens a page of another site in its first tab.
        _open(service, "first", f"{other_site}/saved-sign-in.html")
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "second", f"{pages}/saved-sign-in.html?sign-out")
        new_tab = service.post(
            "/browser/navigate",
            json={**_as("first"), "url": f"{pages}/saved-sign-in.html", "new_tab": True},
        )
        later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert new_tab.status_code == 200, new_tab.text
    assert "Token: signed out" in new_tab.json()["snapshot"], new_tab.text
    assert "Token: signed out" in later, later


def _read_local_storage_after(
    monkeypatch: pytest.MonkeyPatch, delay: Callable[[], Awaitable[object]]
) -> None:
    """Each read of a page's local storage for writing back waits on `delay` first, as on a
    machine too loaded to answer within a request's reply."""
    read = browser_sign_ins._local_storage  # pyright: ignore[reportPrivateUsage] - the read a loaded machine makes slow

    async def late(session: ReadySession) -> dict[str, Items]:
        await delay()
        return await read(session)

    monkeypatch.setattr(browser_sign_ins, "_local_storage", late)


def test_a_sign_out_written_after_the_reply_reaches_a_task_started_next(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
        _read_local_storage_after(monkeypatch, lambda: asyncio.sleep(2.5))
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-out")
        later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed out" in later and "Token: signed out" in later, later


def test_a_browser_waiting_for_a_write_to_land_holds_up_no_other_tasks_request(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    released = threading.Event()
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "other", f"{pages}/saved-sign-in.html")
        _read_local_storage_after(monkeypatch, lambda: asyncio.to_thread(released.wait, 30))
        _open(service, "busy", f"{pages}/saved-sign-in.html?sign-in")
        with ThreadPoolExecutor(2) as pool:
            try:
                starting = pool.submit(_open, service, "later", f"{pages}/saved-sign-in.html")
                time.sleep(0.5)
                meanwhile = pool.submit(_open, service, "other", f"{pages}/saved-sign-in.html")
                other = meanwhile.result(timeout=10)
                still_waiting = not starting.done()
            finally:
                released.set()
            later = starting.result(timeout=30)

    assert "Cookie: signed out" in other, other
    assert still_waiting
    assert "Cookie: signed in as Dana" in later and "Token: signed in as Dana" in later, later


def test_a_closing_browser_begins_no_write_after_its_last_and_logs_why_that_one_failed(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SignIns(tmp_path)
    sign_ins = browser_sign_ins.BrowserSignIns(store)
    writes: list[str] = []

    async def write_back(_: ReadySession) -> None:
        writes.append("write")
        raise RuntimeError("the page went away")

    monkeypatch.setattr(sign_ins, "_write_back", write_back)
    session = cast(ReadySession, object())

    async def close_then_save() -> None:
        await sign_ins.save(session, closing=True, longest=5)
        await sign_ins.save(session, closing=False, longest=5)
        await store.landed()

    with caplog.at_level(logging.WARNING, logger="cloud_computer.browser_sign_ins"):
        asyncio.run(close_then_save())

    assert writes == ["write"]
    [warned] = caplog.records
    assert warned.exc_info is not None and "the page went away" in str(warned.exc_info[1])


def test_a_sign_out_while_the_page_is_too_busy_to_read_is_kept_when_the_browser_closes(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
        _open(service, "first", f"{pages}/busy-sign-out.html")
        time.sleep(1.5)

    with service_on(data_dir, give_up_after=25) as service:
        later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed out" in later and "Token: signed out" in later, later


def test_an_unreadable_store_is_set_aside_and_the_service_starts_with_an_empty_one(
    data_dir: Path, pages: str
) -> None:
    store = data_dir / "sign-ins"
    store.mkdir(mode=0o700, parents=True)
    (store / "sign-ins.json").write_text('{"cookies": {')

    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "first", f"{pages}/saved-sign-in.html?sign-in")
    with service_on(data_dir, give_up_after=25) as service:
        later = _open(service, "later", f"{pages}/saved-sign-in.html")

    assert "Cookie: signed in as Dana" in later and "Token: signed in as Dana" in later, later
    set_aside = [path for path in store.iterdir() if path.name.startswith("sign-ins.unreadable-")]
    assert [path.read_text() for path in set_aside] == ['{"cookies": {']


def test_two_tasks_act_on_the_same_site_at_the_same_time(
    service: TestClient, pages: str, page_signal: str
) -> None:
    visited = uuid4().hex
    held = _page(service, "first", f"{pages}/saved-sign-in.html?hold={page_signal}&visit={visited}")
    other = _page(service, "second", f"{pages}/saved-sign-in.html")
    with ThreadPoolExecutor(1) as pool, httpx.Client(base_url=pages, timeout=5) as site:
        waiting = pool.submit(
            service.post,
            "/browser/click",
            json={**_as("first"), "ref": ref_of(held, "button", "Wait for the site")},
        )
        deadline = time.monotonic() + 10
        while site.get(f"/page-signals/{visited}").text != "visited":
            assert time.monotonic() < deadline, "The first task's click never reached the site."
            time.sleep(0.05)

        typed = service.post(
            "/browser/type",
            json={**_as("second"), "ref": ref_of(other, "textbox", "Note"), "text": "Meanwhile"},
        )
        still_waiting = not waiting.done()
        site.post(f"/page-signals/{page_signal}")
        answered = waiting.result(timeout=30)

    assert typed.status_code == 200, typed.text
    assert still_waiting
    assert answered.status_code == 200, answered.text


def test_atlas_stays_off_a_site_while_the_user_holds_take_over_on_a_page_there(
    service: TestClient, pages: str
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    other = _page(service, "working", f"{pages}/saved-sign-in.html")
    typing = {**_as("working"), "ref": ref_of(other, "textbox", "Note"), "text": "Dana"}
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    refused = service.post("/browser/type", json=typing)

    assert refused.status_code == 423, refused.text
    assert "Take over" in refused.json()["error"] and "hand back" in refused.json()["error"]
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    typed = service.post("/browser/type", json=typing)
    assert typed.status_code == 200, typed.text


def test_atlas_opens_no_page_of_a_site_the_user_holds_until_hand_back(
    service: TestClient, pages: str
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    _open(service, "working", f"{pages.replace('127.0.0.1', 'localhost')}/saved-sign-in.html")
    opening = {**_as("working"), "url": f"{pages}/saved-sign-in.html?sign-out"}
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    refused = service.post("/browser/navigate", json=opening)

    assert refused.status_code == 423, refused.text
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    assert service.post("/browser/navigate", json=opening).status_code == 200


def test_going_back_or_forward_onto_a_site_the_user_holds_waits_for_hand_back(
    service: TestClient, pages: str
) -> None:
    held = f"{pages}/saved-sign-in.html"
    elsewhere = f"{pages.replace('127.0.0.1', 'localhost')}/saved-sign-in.html"
    _open(service, "signing-in", held)
    _open(service, "back", held)
    _open(service, "back", elsewhere)
    _open(service, "forward", elsewhere)
    _open(service, "forward", held)
    assert service.post("/browser/back", json=_as("forward")).status_code == 200
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    went_back = service.post("/browser/back", json=_as("back"))
    went_forward = service.post("/browser/history", json={**_as("forward"), "action": "forward"})

    assert went_back.status_code == 423, went_back.text
    assert went_forward.status_code == 423, went_forward.text
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    assert service.post("/browser/back", json=_as("back")).status_code == 200


def test_refreshing_a_page_of_a_site_the_user_holds_waits_for_hand_back(
    service: TestClient, pages: str
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    _open(service, "working", f"{pages}/saved-sign-in.html")
    refreshing = {**_as("working"), "action": "refresh"}
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    refused = service.post("/browser/history", json=refreshing)

    assert refused.status_code == 423, refused.text
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    assert service.post("/browser/history", json=refreshing).status_code == 200


def test_a_take_over_that_fails_keeps_atlas_off_no_site(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    other = _page(service, "working", f"{pages}/saved-sign-in.html")

    async def fails(control: Control) -> None:
        raise RuntimeError("The screen didn't change hands.")

    monkeypatch.setattr(Control, "take_over_safely", fails)
    with pytest.raises(RuntimeError):
        service.post("/screen/take-over", json={"task_id": "signing-in"})
    typed = service.post(
        "/browser/type",
        json={**_as("working"), "ref": ref_of(other, "textbox", "Note"), "text": "Dana"},
    )

    assert typed.status_code == 200, typed.text


def test_a_take_over_on_a_page_with_no_site_holds_the_first_site_its_page_shows(
    tmp_path: Path,
) -> None:
    holds = SiteHolds(tmp_path)
    shown = {"signing-in": "about:blank"}

    async def held_on(url: str) -> bool:
        try:
            async with holds.writer(url, lambda task: shown.get(task, "")):
                return False
        except DisplayBusy:
            return True

    async def check() -> tuple[bool, bool, bool, bool]:
        await holds.take_over("signing-in", "", held=lambda: None)
        before = await held_on("https://portal.example/account")
        shown["signing-in"] = "https://portal.example/login"
        after = await held_on("https://portal.example/account")
        shown["signing-in"] = "https://elsewhere.example/"
        stays = await held_on("https://portal.example/account")
        holds.hand_back("signing-in")
        return before, after, stays, await held_on("https://portal.example/account")

    assert asyncio.run(check()) == (False, True, True, False)


@pytest.mark.parametrize("started_on", ["", "https://portal.example/login"])
def test_take_over_also_holds_sites_the_user_navigates_to(tmp_path: Path, started_on: str) -> None:
    holds = SiteHolds(tmp_path)
    shown = {"signing-in": "https://portal.example/login"}

    async def held_on(url: str) -> bool:
        try:
            async with holds.writer(url, lambda task: shown.get(task, "")):
                return False
        except DisplayBusy:
            return True

    async def check() -> None:
        nonlocal holds
        await holds.take_over("signing-in", started_on, held=lambda: None)
        assert await held_on("https://portal.example/account")
        shown["signing-in"] = "https://identity.example/login"
        assert await held_on("https://identity.example/account")
        assert await held_on("https://portal.example/account")
        holds = SiteHolds(tmp_path)
        assert await held_on("https://identity.example/account")
        holds.hand_back("signing-in")
        assert not await held_on("https://identity.example/account")
        assert not await held_on("https://portal.example/account")

    asyncio.run(check())


def test_a_password_managers_fill_stays_off_a_site_the_user_holds_until_hand_back(
    service: TestClient, pages: str
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    other = _page(service, "working", f"{pages}/saved-sign-in.html")
    filling = {**_as("working"), "manager": "bitwarden", "ref": ref_of(other, "textbox", "Note")}
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    refused = service.post("/browser/password-managers/fill", json=filling)

    assert refused.status_code == 423, refused.text
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    filled = service.post("/browser/password-managers/fill", json=filling)
    assert filled.status_code == 200, filled.text


def test_a_desktop_action_stays_off_a_site_the_user_holds_until_hand_back(
    service: TestClient, pages: str
) -> None:
    _open(service, "signing-in", f"{pages}/saved-sign-in.html")
    _open(service, "working", f"{pages}/saved-sign-in.html")
    acting = {**_as("working"), "observation_id": "o-1", "action": "click", "x": 10, "y": 10}
    assert service.post("/screen/take-over", json={"task_id": "signing-in"}).status_code == 200

    refused = service.post("/computer/action", json=acting)

    assert refused.status_code == 423, refused.text
    assert service.post("/screen/hand-back", json={"task_id": "signing-in"}).status_code == 200
    # These tests' Chrome has no display of its own, so the action itself then says so.
    acted = service.post("/computer/action", json=acting)
    assert acted.status_code != 423 and "display" in acted.json()["error"], acted.text


def test_a_hold_covers_the_site_however_its_address_writes_the_port(tmp_path: Path) -> None:
    holds = SiteHolds(tmp_path)

    async def held_on(url: str) -> bool:
        try:
            async with holds.writer(url):
                return False
        except DisplayBusy:
            return True

    async def check() -> tuple[bool, bool, bool]:
        await holds.take_over("signing-in", "https://portal.example:443/login", held=lambda: None)
        return (
            await held_on("https://portal.example/account"),
            await held_on("https://portal.example:8443/account"),
            await held_on("https://portal.example:99999/broken"),
        )

    assert asyncio.run(check()) == (True, False, False)


def test_a_take_over_interrupts_input_only_once_its_hold_is_placed(tmp_path: Path) -> None:
    # Re-review of PR #261: Take over interrupted Atlas's input under way before a hold that then
    # failed (the site held in another task), so the input stopped for a Take over that never was.
    holds = SiteHolds(tmp_path)
    interrupted: list[str] = []

    async def check() -> None:
        await holds.take_over("signing-in", "https://portal.example/login", held=lambda: None)
        with pytest.raises(DisplayBusy):
            await holds.take_over(
                "working", "https://portal.example/account", held=lambda: interrupted.append("w")
            )
        assert interrupted == []
        # Placed, it interrupts before it waits for the inputs under way there to finish.
        async with holds.writer("https://crm.example/notes"):
            waiting = asyncio.create_task(
                holds.take_over(
                    "working", "https://crm.example/notes", held=lambda: interrupted.append("w")
                )
            )
            await asyncio.sleep(0.1)
            assert interrupted == ["w"]
            assert not waiting.done()
        await waiting

    asyncio.run(check())


def _press(service: TestClient, task: str, label: str) -> str:
    page = service.post("/browser/snapshot", json=_as(task)).json()
    clicked = service.post(
        "/browser/click", json={**_as(task), "ref": ref_of(page, "button", label)}
    )
    assert clicked.status_code == 200, clicked.text
    return str(clicked.json()["snapshot"])


def test_a_session_cookie_sign_in_reaches_a_later_task_and_the_site_can_still_change_it(
    service: TestClient, pages: str
) -> None:
    _open(service, "first", f"{pages}/site-session.html")
    _press(service, "first", "Sign in")

    later = _open(service, "later", f"{pages}/site-session.html")

    assert "cookie alice" in later and "user alice" in later, later
    assert "user alice-renewed" in _press(service, "later", "Renew")


def test_hand_back_after_the_sites_session_changed_asks_for_no_account(
    service: TestClient, pages: str
) -> None:
    _open(service, "first", f"{pages}/site-session.html")
    _press(service, "first", "Sign in")
    assert service.post("/screen/take-over", json={"task_id": "first"}).status_code == 200

    handed_back = service.post("/screen/hand-back", json={"task_id": "first"})

    assert handed_back.status_code == 200, handed_back.text
    assert handed_back.json()["holder"] == "atlas"


def test_picking_a_sign_in_for_a_task_is_gone_and_its_old_records_stay_for_a_rollback(
    data_dir: Path,
) -> None:
    old = data_dir / "site-accounts"
    old.mkdir(parents=True)
    (old / "selections.json").write_text('{"task": {"https://portal.example": "a1"}}')
    (old / "a1.json").write_text('{"label": "Work", "state": {"cookies": []}}')
    selection = {"task_id": "task", "origin": "https://portal.example", "label": "Work"}
    share = {"source_task_id": "task", "target_task_id": "other", **selection}

    with service_on(data_dir) as service:
        selected = service.post("/accounts/select", json=selection)
        shared = service.post("/accounts/share", json=share)

    assert (selected.status_code, shared.status_code) == (404, 404)
    # The release before this one still reads them, so they go only in a later release.
    assert (old / "selections.json").read_text() == '{"task": {"https://portal.example": "a1"}}'
    assert (old / "a1.json").is_file()
