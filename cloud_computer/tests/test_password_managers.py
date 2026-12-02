"""Password managers: signed in once, by the user with Take over, usable in every task's browser.

The managers keep their sign-in in their own extension storage, per Chrome profile, which saved
sign-ins don't carry. Keeper (`tests/extensions/keeper`) is a small manager standing in for
1Password and Bitwarden: it keeps its account in chrome.storage.local and IndexedDB, its unlock in
chrome.storage.session (or, set never to lock, its key in chrome.storage.local under Bitwarden's
own keys), answers its popup as Bitwarden's and 1Password's popups settle, and fills from an inline
menu opened by ArrowDown and chosen with Enter. A test page signs it in, unlocks it or sets it never
to lock by its address (`?keeper-sign-in=<name>`, `?keeper-unlock`, `?keeper-never-lock`), as the
user would in its own window.
"""

import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer import chrome, password_managers
from tests.conftest import service_on
from tests.test_working_a_page import ref_of

KEEPER = Path(__file__).parent / "extensions"
KEEPER_ID = "nokcdbifnhmkmjmhjccpbdllnlgckfmd"


@pytest.fixture(autouse=True)
def keeper_is_the_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chrome loads Keeper as the image's Chrome loads the managers, and it stands in for
    Bitwarden, whose popup routes it answers with."""
    monkeypatch.setattr(chrome, "EXTENSIONS", KEEPER)
    monkeypatch.setattr(password_managers, "MANAGERS", {"bitwarden": KEEPER_ID})


@pytest.fixture
def keeper_service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=25) as client:
        yield client


def _as(task: str) -> dict[str, str]:
    return {"session_id": task, "task_id": task, "trigger": "chat"}


def _open(service: TestClient, task: str, url: str) -> dict[str, object]:
    opened = service.post("/browser/navigate", json={**_as(task), "url": url})
    assert opened.status_code == 200, opened.text
    return opened.json()


def _status(service: TestClient, task: str) -> dict[str, object]:
    answered = service.post("/browser/password-managers", json=_as(task))
    assert answered.status_code == 200, answered.text
    (keeper,) = answered.json()["managers"]
    return keeper


def _connect(service: TestClient, task: str, manager: str = "bitwarden") -> dict[str, object]:
    connected = service.post(
        "/browser/password-managers/connect", json={**_as(task), "manager": manager}
    )
    assert connected.status_code == 200, connected.text
    return connected.json()


def _sign_in_with_take_over(
    service: TestClient,
    task: str,
    pages: str,
    *,
    manager: str = "bitwarden",
    never_lock: bool = False,
) -> None:
    """Atlas connects the manager; the user signs in to it in this task's browser (and, with
    `never_lock`, sets it never to lock), then hands it back."""
    _open(service, task, f"{pages}/manager-sign-in.html")
    _connect(service, task, manager)
    _open(service, task, f"{pages}/manager-sign-in.html?keeper-sign-in=Dana")
    if never_lock:
        _open(service, task, f"{pages}/manager-sign-in.html?keeper-never-lock")
    assert service.post("/screen/take-over", json={"task_id": task}).status_code == 200
    assert service.post("/screen/hand-back", json={"task_id": task}).status_code == 200


def test_a_manager_signed_in_in_one_task_is_signed_in_in_a_task_started_later(
    keeper_service: TestClient, pages: str
) -> None:
    _sign_in_with_take_over(keeper_service, "first", pages)
    assert _status(keeper_service, "first") == {
        "name": "bitwarden",
        "installed": True,
        "connected": True,
        "unlocked": True,
        "stays_unlocked": False,
    }

    _open(keeper_service, "later", f"{pages}/manager-sign-in.html")

    # Its sign-in came with it; its unlock is in the first browser's memory, as the managers keep
    # it, so it starts locked.
    assert _status(keeper_service, "later") == {
        "name": "bitwarden",
        "installed": True,
        "connected": True,
        "unlocked": False,
        "stays_unlocked": False,
    }


def test_a_manager_the_user_set_never_to_lock_is_unlocked_in_a_task_started_later(
    keeper_service: TestClient, pages: str
) -> None:
    _sign_in_with_take_over(keeper_service, "first", pages, never_lock=True)
    assert _status(keeper_service, "first")["stays_unlocked"] is True

    _open(keeper_service, "later", f"{pages}/manager-sign-in.html")

    # Bitwarden's vault timeout "Never" keeps its key in its own chrome.storage.local, which the
    # store carries: the later browser unlocks itself, and nothing passed through Atlas.
    assert _status(keeper_service, "later") == {
        "name": "bitwarden",
        "installed": True,
        "connected": True,
        "unlocked": True,
        "stays_unlocked": True,
    }


def test_1password_says_from_its_own_popup_whether_it_is_signed_in_and_unlocked(
    keeper_service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(password_managers, "MANAGERS", {"1password": KEEPER_ID})
    _open(keeper_service, "first", f"{pages}/manager-sign-in.html")
    signed_out = _connect(keeper_service, "first", "1password")

    _sign_in_with_take_over(keeper_service, "first", pages, manager="1password")
    signed_in = _status(keeper_service, "first")
    _open(keeper_service, "later", f"{pages}/manager-sign-in.html")
    later = _status(keeper_service, "later")

    assert (signed_out["connected"], signed_out["unlocked"]) == (False, False)
    assert (signed_in["connected"], signed_in["unlocked"]) == (True, True)
    # 1Password locks whenever its browser closes, unless paired with its desktop app, which
    # the cloud computer doesn't run: a later task's browser finds it signed in and locked.
    assert later == {
        "name": "1password",
        "installed": True,
        "connected": True,
        "unlocked": False,
        "stays_unlocked": False,
    }


def test_a_manager_the_user_never_connected_is_not_loaded(
    keeper_service: TestClient, pages: str
) -> None:
    _open(keeper_service, "first", f"{pages}/manager-sign-in.html")

    assert _status(keeper_service, "first") == {
        "name": "bitwarden",
        "installed": True,
        "connected": False,
        "unlocked": False,
        "stays_unlocked": False,
    }
    page = _open(keeper_service, "first", f"{pages}/manager-sign-in.html")
    filled = keeper_service.post(
        "/browser/password-managers/fill",
        json={**_as("first"), "manager": "bitwarden", "ref": ref_of(page, "textbox", "Email")},
    )
    assert filled.json() == {"manager": "bitwarden", "username": False, "password": False}


def test_a_manager_connected_but_not_signed_in_to_reads_as_not_connected(
    keeper_service: TestClient, pages: str
) -> None:
    _open(keeper_service, "first", f"{pages}/manager-sign-in.html")

    assert _connect(keeper_service, "first") == {
        "name": "bitwarden",
        "installed": True,
        "connected": False,
        "unlocked": False,
        "stays_unlocked": False,
    }
    # Its popup was read in a hidden tab, closed again: the task's own tabs are as they were.
    tabs = keeper_service.post("/browser/tabs", json={**_as("first"), "action": "list"})
    assert [tab["url"] for tab in tabs.json()["tabs"]] == [f"{pages}/manager-sign-in.html"]


def test_the_sign_in_outlasts_a_restart_and_only_the_service_user_can_write_it(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _sign_in_with_take_over(service, "first", pages)

    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "after-restart", f"{pages}/manager-sign-in.html")
        assert _status(service, "after-restart")["connected"] is True

    store = data_dir / "password-managers"
    assert stat.S_IMODE(store.stat().st_mode) == 0o700
    for found in store.rglob("*"):
        assert stat.S_IMODE(found.stat().st_mode) in {0o700, 0o600}, found


def test_a_task_that_started_before_the_sign_in_does_not_sign_the_manager_out(
    data_dir: Path, pages: str
) -> None:
    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "earlier", f"{pages}/manager-sign-in.html")
        _sign_in_with_take_over(service, "first", pages)
    # Both browsers closed as the service stopped: the earlier one's signed-out copy is older
    # than the sign-in and is not written over it.

    with service_on(data_dir, give_up_after=25) as service:
        _open(service, "later", f"{pages}/manager-sign-in.html")
        assert _status(service, "later")["connected"] is True


def test_the_manager_fills_the_sign_in_and_atlas_reads_only_which_fields_it_filled(
    keeper_service: TestClient, pages: str
) -> None:
    _sign_in_with_take_over(keeper_service, "first", pages)
    page = _open(keeper_service, "first", f"{pages}/manager-sign-in.html")

    filled = keeper_service.post(
        "/browser/password-managers/fill",
        json={**_as("first"), "manager": "bitwarden", "ref": ref_of(page, "textbox", "Email")},
    )

    assert filled.status_code == 200, filled.text
    assert filled.json() == {"manager": "bitwarden", "username": True, "password": True}
    assert "keeper-secret" not in filled.text
    read = keeper_service.post("/browser/snapshot", json=_as("first"))
    assert read.status_code == 200, read.text
    assert "keeper-secret" not in read.text


def test_a_locked_manager_fills_nothing(keeper_service: TestClient, pages: str) -> None:
    _sign_in_with_take_over(keeper_service, "first", pages)
    page = _open(keeper_service, "later", f"{pages}/manager-sign-in.html")

    filled = keeper_service.post(
        "/browser/password-managers/fill",
        json={**_as("later"), "manager": "bitwarden", "ref": ref_of(page, "textbox", "Email")},
    )

    assert filled.status_code == 200, filled.text
    assert filled.json() == {"manager": "bitwarden", "username": False, "password": False}
