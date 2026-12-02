"""Field edits return what the website accepted, through the guarded HTTP boundary."""

import pytest
from fastapi.testclient import TestClient

from tests.conftest import ASKER
from tests.page_view import line_of
from tests.test_working_a_page import open_page, ref_of


def test_formatted_input_reports_the_value_the_page_accepted(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")

    response = service.post(
        "/browser/type", json={**ASKER, "ref": ref_of(page, "textbox", "Budget"), "text": "1234"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["input"] == {
        "value": "1,234",
        "matches": False,
        "autocomplete": False,
        "truncated": False,
    }


def test_appending_preserves_the_existing_field_value(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")

    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Notes"), "text": " world", "append": True},
    )

    assert response.status_code == 200, response.text
    assert response.json()["input"] == {
        "value": "Hello world",
        "matches": True,
        "autocomplete": False,
        "truncated": False,
    }


def test_multiline_text_is_inserted_without_an_enter_submission(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")

    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Message"), "text": "First\nSecond"},
    )

    assert response.status_code == 200, response.text
    assert "Unexpected submit" not in response.json()["snapshot"]
    assert response.json()["input"]["value"] == "First\nSecond"


def test_autocomplete_feedback_identifies_suggestion_driven_input(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type", json={**ASKER, "ref": ref_of(page, "combobox", "Company"), "text": "Acme"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["input"]["autocomplete"] is True


def test_one_line_fields_refuse_line_breaks_without_typing(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Notes"), "text": "Hello\nWorld"},
    )
    assert response.status_code == 400, response.text
    observed = service.post("/browser/snapshot", json=ASKER).json()
    assert '"Notes" = "Hello"' in line_of(observed["snapshot"], "textbox", "Notes")


def test_autocomplete_returns_the_suggestions_before_the_next_step(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type", json={**ASKER, "ref": ref_of(page, "combobox", "Company"), "text": "Acme"}
    )
    assert response.status_code == 200, response.text
    assert "Acme Incorporated" in response.json()["snapshot"]


@pytest.mark.parametrize("text", ["", "\nWorld"])
def test_empty_and_multiline_append_keep_existing_content(
    service: TestClient, pages: str, text: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Message"), "text": text, "append": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["input"]["value"] == "Hello" + text


def test_input_feedback_agrees_with_the_returned_page(service: TestClient, pages: str) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "textbox", "Validated"), "text": "accepted"},
    )
    assert response.status_code == 200, response.text
    shown = line_of(response.json()["snapshot"], "textbox", "Validated")
    accepted = "REJECTED" if '= "REJECTED"' in shown else "accepted"
    assert response.json()["input"]["value"] == accepted
    assert response.json()["input"]["matches"] is (accepted == "accepted")


def test_unsupported_number_append_refuses_without_changing_the_field(
    service: TestClient, pages: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type",
        json={**ASKER, "ref": ref_of(page, "spinbutton", "Quantity"), "text": "3", "append": True},
    )
    assert response.status_code == 400, response.text
    observed = service.post("/browser/snapshot", json=ASKER).json()
    assert 'spinbutton "Quantity" = "12"' in observed["snapshot"]


@pytest.mark.parametrize(
    ("field", "text", "append", "expected"),
    [
        ("plain", "World", False, "World"),
        ("emptyeditable", "World", False, "World"),
        ("rich", "!", True, "HelloWorld!"),
        ("rich", "  Hello  ", False, "  Hello  "),
    ],
)
def test_rich_editing_reports_the_actual_text_without_serialization_changes(
    service: TestClient, pages: str, field: str, text: str, append: bool, expected: str
) -> None:
    page = open_page(service, f"{pages}/input-feedback.html")
    response = service.post(
        "/browser/type",
        json={
            **ASKER,
            "ref": ref_of(page, "textbox", identity=field),
            "text": text,
            "append": append,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["input"]["value"] == expected
    assert response.json()["input"]["matches"] is True
