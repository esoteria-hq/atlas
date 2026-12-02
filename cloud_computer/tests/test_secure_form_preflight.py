"""The Secure Form's checks on the service: before the card shows, every target is checked on the
live page (`/browser/fill-private/preflight`), and nothing is typed; a field the form can't reach
is refused with its reason, as a fill would be. A field the page moved is filled again at its new
target by a second private fill, which is how a held value is remapped."""

from typing import Any

from fastapi.testclient import TestClient

from tests.test_private_fill import EMAIL, OWNER, PASSWORD, field_ref, fill, opened, title

type Json = dict[str, Any]


def preflight(service: TestClient, origin: str, *fields: Json) -> Json:
    response = service.post(
        "/browser/fill-private/preflight", json={**OWNER, "origin": origin, "fields": list(fields)}
    )
    assert response.status_code == 200, response.json()
    return response.json()


def test_fields_the_form_cant_reach_are_refused_before_anything_is_asked(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-unreachable.html")

    checked = preflight(
        service,
        pages,
        {"id": "answer", "kind": "other_secret", "target": {"label": "Security answer"}},
        {"id": "pin", "kind": "other_secret", "target": {"label": "PIN"}},
        {"id": "memorable", "kind": "other_secret", "target": {"label": "Memorable word"}},
        {"id": "nickname", "kind": "plain", "target": {"selector": "#nickname"}},
    )

    assert [(each["id"], each["status"], each["reason"]) for each in checked["fields"]] == [
        ("answer", "refused", "closed_shadow_root"),
        ("pin", "refused", "other_site_frame"),
        ("memorable", "missing", None),
        ("nickname", "reachable", None),
    ]
    assert checked["fields"][0]["detail"] == (
        "The field is in a part of the page closed to Atlas (a closed shadow root), so nothing "
        "was typed in it: take over to fill it."
    )
    assert "frame from another site" in checked["fields"][1]["detail"]


def test_a_checked_login_says_which_fields_take_one_line_and_types_nothing(
    service: TestClient, pages: str
) -> None:
    page = opened(service, f"{pages}/private-login.html")

    checked = preflight(
        service,
        pages,
        {"id": "username", "kind": "username", "target": {"ref": field_ref(page, "Email")}},
        {"id": "password", "kind": "password", "target": {"label": "Password"}},
    )

    assert checked == {
        "fields": [
            {
                "id": "username",
                "status": "reachable",
                "reason": None,
                "detail": "",
                "one_line": True,
            },
            {
                "id": "password",
                "status": "reachable",
                "reason": None,
                "detail": "",
                "one_line": True,
            },
        ]
    }
    assert title(service) == "Sign in to Acme"
    receipt = fill(
        service,
        pages,
        {
            "id": "username",
            "kind": "username",
            "target": {"ref": field_ref(page, "Email")},
            "value": EMAIL,
        },
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )
    assert [each["status"] for each in receipt["fields"]] == ["filled", "filled"]
    assert title(service) == "email right, password right"


def test_a_page_on_another_site_is_not_checked(service: TestClient, pages: str) -> None:
    opened(service, f"{pages}/private-login.html")
    elsewhere = pages.replace("127.0.0.1", "localhost")

    refused = service.post(
        "/browser/fill-private/preflight",
        json={
            **OWNER,
            "origin": elsewhere,
            "fields": [{"id": "code", "kind": "otp", "target": {"label": "Code"}}],
        },
    )

    assert refused.status_code == 409
    assert refused.json()["error"] == (
        f"The page in front is on {pages}, not {elsewhere}: open that site's page first."
    )


def test_a_field_missed_at_one_target_is_filled_at_its_new_one(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-login.html")

    missed = fill(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"label": "Passcode"}, "value": PASSWORD},
    )
    remapped = fill(
        service,
        pages,
        {
            "id": "password",
            "kind": "password",
            "target": {"selector": "#password"},
            "value": PASSWORD,
        },
    )

    assert [each["status"] for each in missed["fields"]] == ["missing"]
    assert [each["status"] for each in remapped["fields"]] == ["filled"]
    assert title(service) == "email wrong, password right"
