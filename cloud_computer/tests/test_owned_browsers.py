"""Concurrent task browsers retain independent pages through the service API."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from httpx2 import Response


def test_two_tasks_keep_their_own_page_and_tabs(service: TestClient, pages: str) -> None:
    first = {"session_id": "browser-a", "trigger": "chat", "task_id": "browser-a"}
    second = {"session_id": "browser-b", "trigger": "chat", "task_id": "browser-b"}

    def open_page(item: dict[str, str]) -> Response:
        return service.post("/browser/navigate", json=item)

    with ThreadPoolExecutor(max_workers=2) as executor:
        opened = list(
            executor.map(
                open_page,
                [
                    {**first, "url": f"{pages}/form.html"},
                    {**second, "url": f"{pages}/empty-credential.html"},
                ],
            )
        )
    assert [response.status_code for response in opened] == [200, 200]
    a = service.post("/browser/snapshot", json=first)
    b = service.post("/browser/snapshot", json=second)
    assert a.json()["url"] == f"{pages}/form.html"
    assert b.json()["url"] == f"{pages}/empty-credential.html"
    first_tabs = service.post("/browser/tabs", json={**first, "action": "list"}).json()["tabs"]
    second_tabs = service.post("/browser/tabs", json={**second, "action": "list"}).json()["tabs"]
    assert all(tab["url"] != f"{pages}/empty-credential.html" for tab in first_tabs)
    assert all(tab["url"] != f"{pages}/form.html" for tab in second_tabs)


def test_a_tasks_browser_page_survives_a_service_restart(tmp_path: Path, pages: str) -> None:
    from tests.conftest import service_on

    owner = {"session_id": "resume-page", "trigger": "chat", "task_id": "resume-page"}
    with service_on(tmp_path) as before:
        assert (
            before.post(
                "/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"}
            ).status_code
            == 200
        )
    with service_on(tmp_path) as after:
        page = after.post("/browser/snapshot", json=owner)
        assert page.status_code == 200
        assert page.json()["url"] == f"{pages}/pricing.html"


def test_a_disconnected_login_hold_can_park_without_releasing_protection(
    tmp_path: Path,
    pages: str,
) -> None:
    from cloud_computer.app import create_app
    from cloud_computer.keys import hash_of

    app = create_app(
        data_dir=tmp_path, key_hash=hash_of("capacity-test"), headless=True, browser_limit=1
    )
    first = {"session_id": "held", "trigger": "chat", "task_id": "held"}
    second = {"session_id": "other", "trigger": "chat", "task_id": "other"}
    other_site = pages.replace("127.0.0.1", "localhost")
    with TestClient(app, headers={"Authorization": "Bearer capacity-test"}) as client:
        assert (
            client.post(
                "/browser/navigate", json={**first, "url": f"{pages}/form.html"}
            ).status_code
            == 200
        )
        assert client.post("/screen/take-over", json={"task_id": "held"}).status_code == 200
        assert (
            client.post(
                "/browser/navigate", json={**second, "url": f"{other_site}/pricing.html"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/browser/navigate", json={**second, "url": f"{pages}/pricing.html"}
            ).status_code
            == 423
        )
        assert client.get("/screen/control", params={"task_id": "held"}).json()["holder"] == "rep"
        assert client.post("/browser/release", json=second).status_code == 200
        assert client.post("/browser/snapshot", json=first).status_code == 409
        assert client.post("/screen/hand-back", json={"task_id": "held"}).status_code == 200
        assert client.post("/browser/snapshot", json=first).json()["url"] == f"{pages}/form.html"


def test_a_live_execution_lease_owns_capacity_until_explicit_release(
    tmp_path: Path,
    pages: str,
) -> None:
    from cloud_computer.app import create_app
    from cloud_computer.keys import hash_of

    app = create_app(
        data_dir=tmp_path,
        key_hash=hash_of("capacity-test"),
        headless=True,
        browser_limit=1,
        holder_quiet_after=0,
    )
    first = {"session_id": "live", "trigger": "chat", "task_id": "live", "epoch": 1}
    second = {"session_id": "queued", "trigger": "chat", "task_id": "queued", "epoch": 1}
    with TestClient(app, headers={"Authorization": "Bearer capacity-test"}) as client:
        assert client.post("/tasks/claim", json=first).status_code == 200
        assert (
            client.post(
                "/browser/navigate", json={**first, "url": f"{pages}/form.html"}
            ).status_code
            == 200
        )
        assert client.post("/tasks/claim", json=second).status_code == 200
        assert (
            client.post(
                "/browser/navigate", json={**second, "url": f"{pages}/pricing.html"}
            ).status_code
            == 423
        )
        assert client.post("/browser/release", json=first).status_code == 200
        assert (
            client.post(
                "/browser/navigate", json={**second, "url": f"{pages}/pricing.html"}
            ).status_code
            == 200
        )


def test_a_page_opened_in_a_new_tab_leaves_the_first_one_open(
    service: TestClient, pages: str
) -> None:
    owner = {"session_id": "two-tabs", "trigger": "chat", "task_id": "two-tabs"}
    first = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    second = service.post(
        "/browser/navigate", json={**owner, "url": f"{pages}/pricing.html", "new_tab": True}
    )

    assert (first.status_code, second.status_code) == (200, 200)
    assert second.json()["url"] == f"{pages}/pricing.html"
    tabs = service.post("/browser/tabs", json={**owner, "action": "list"}).json()["tabs"]
    assert [tab["url"] for tab in tabs] == [f"{pages}/form.html", f"{pages}/pricing.html"]
    assert [tab["current"] for tab in tabs] == [False, True]
    back = service.post("/browser/tabs", json={**owner, "action": "switch", "tab": 1})
    assert back.json()["page"]["url"] == f"{pages}/form.html"
