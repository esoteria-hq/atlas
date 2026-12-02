"""Skip after Take over, Grok Bot's way (`EndGrokBotBoxHandoff` checks no page): a declined Hand
back gives the task back to Atlas even while a field the user filled still holds its value. It
is safe because every way Atlas sees or acts on a page checks the page itself as it asks: each
read, picture and input is refused, no picture is released, and the value reaches no answer and
no file the service keeps."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests import page_view
from tests.conftest import ASKER, apply_page_change, service_on

# What `pages/typed-password.html` puts in its password field, as the user typing would.
TYPED = "typed-by-the-user-4417"
ASKED = {**ASKER, "task_id": "signing-in"}
TASK = {"task_id": "signing-in"}

READS_AND_INPUTS: list[tuple[str, dict[str, object]]] = [
    ("/browser/snapshot", {}),
    ("/browser/read", {}),
    ("/browser/find", {"selector": "input"}),
    ("/browser/search", {"pattern": "Sign"}),
    ("/browser/regions", {}),
    ("/browser/picture", {}),
    ("/browser/picture", {"numbered": True}),
    ("/computer/page-pdf", {}),
    ("/browser/resource-evidence", {}),
    ("/browser/run-code", {"code": "return document.title"}),
    ("/browser/press", {"key": "Enter"}),
    ("/browser/scroll", {"direction": "down"}),
]


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


def test_a_skip_after_the_user_filled_a_password_returns_control_and_atlas_still_sees_nothing(
    service: TestClient, data_dir: Path, pages: str, page_signal: str
) -> None:
    url = f"{pages}/typed-password.html?change={page_signal}"
    page = service.post("/browser/navigate", json={**ASKED, "url": url})
    assert page.status_code == 200, page.text
    snapshot = str(page.json()["snapshot"])
    button = page_view.ref(snapshot, "button", "Sign in")
    email = page_view.ref(snapshot, "textbox", "Email")
    assert service.post("/screen/take-over", json=TASK).status_code == 200
    apply_page_change(pages, page_signal)

    skipped = service.post("/screen/hand-back", json={**TASK, "declined": True})

    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["holder"] == "atlas"
    inputs = [
        ("/browser/evidence", {"ref": button}),
        ("/browser/click", {"ref": button}),
        ("/browser/type", {"ref": email, "text": "x"}),
    ]
    answers = [
        (path, service.post(path, json={**ASKED, **body}))
        for path, body in [*READS_AND_INPUTS, *inputs]
    ]
    for path, answer in answers:
        assert answer.status_code == 409, (path, answer.text)
        assert answer.json().get("fields") == "filled", (path, answer.text)
    tabs = service.post("/browser/tabs", json={**ASKED, "action": "list"})
    for path, answer in [*answers, ("/browser/tabs", tabs)]:
        assert TYPED not in answer.text, path
        assert "jpeg" not in answer.json(), path
    kept = [
        str(file)
        for file in data_dir.rglob("*")
        if file.is_file() and TYPED.encode() in file.read_bytes()
    ]
    assert kept == [], kept


def test_a_hand_back_the_user_finished_still_checks_the_page(
    service: TestClient, pages: str, page_signal: str
) -> None:
    url = f"{pages}/typed-password.html?change={page_signal}"
    assert service.post("/browser/navigate", json={**ASKED, "url": url}).status_code == 200
    assert service.post("/screen/take-over", json=TASK).status_code == 200
    apply_page_change(pages, page_signal)

    done = service.post("/screen/hand-back", json=TASK)

    assert done.status_code == 409, done.text
    assert done.json()["fields"] == "filled"
