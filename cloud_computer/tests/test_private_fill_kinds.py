"""Each private value goes only into its kind of field: a password only into a field that hides
it, and no other secret into a search box or a text area, whose words a page shows or sends on; a
field that doesn't fit is refused with its reason and nothing is typed. Only a single one-time
code presses Enter itself."""

from fastapi.testclient import TestClient

from tests.test_private_fill import EMAIL, OWNER, PASSWORD, field_ref, fill, opened, title
from tests.test_secure_form_preflight import preflight

CODE = "482913"


def test_a_password_goes_only_into_a_password_field(service: TestClient, pages: str) -> None:
    page = opened(service, f"{pages}/private-login.html")

    receipt = fill(
        service,
        pages,
        {
            "id": "password",
            "kind": "password",
            "target": {"ref": field_ref(page, "Email")},
            "value": PASSWORD,
        },
    )

    [field] = receipt["fields"]
    assert (field["status"], field["reason"]) == ("refused", "not_a_password_field")
    assert "isn't a password field" in field["detail"]
    assert title(service) == "Sign in to Acme"


def test_a_secret_never_goes_into_a_search_box_or_a_text_area(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-kinds.html")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"label": "Search"}, "value": CODE},
        {"id": "card", "kind": "card_number", "target": {"label": "Notes"}, "value": "4242"},
        {
            "id": "answer",
            "kind": "other_secret",
            "target": {"selector": "#notes"},
            "value": "otter",
        },
    )

    assert [(each["id"], each["status"], each["reason"]) for each in receipt["fields"]] == [
        ("code", "refused", "not_for_secrets"),
        ("card", "refused", "not_for_secrets"),
        ("answer", "refused", "not_for_secrets"),
    ]
    assert title(service) == "Nothing typed"


def test_plain_words_and_a_username_still_go_into_any_field(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-kinds.html")

    receipt = fill(
        service,
        pages,
        {"id": "query", "kind": "plain", "target": {"label": "Search"}, "value": "acme"},
        {"id": "code", "kind": "otp", "target": {"label": "Code"}, "value": CODE},
    )

    assert [each["status"] for each in receipt["fields"]] == ["filled", "filled"]
    assert title(service) == "search, code typed in"


def test_a_field_of_the_wrong_kind_is_refused_before_the_form_is_shown(
    service: TestClient, pages: str
) -> None:
    opened(service, f"{pages}/private-login.html")

    checked = preflight(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"selector": "#email"}},
        {"id": "username", "kind": "username", "target": {"selector": "#email"}},
    )

    assert [(each["id"], each["status"], each["reason"]) for each in checked["fields"]] == [
        ("password", "refused", "not_a_password_field"),
        ("username", "reachable", None),
    ]


def test_only_a_single_one_time_code_presses_enter_itself(service: TestClient, pages: str) -> None:
    opened(service, f"{pages}/private-login.html")

    refused = service.post(
        "/browser/fill-private",
        json={
            **OWNER,
            "origin": pages,
            "fields": [
                {
                    "id": "password",
                    "kind": "password",
                    "target": {"label": "Password"},
                    "value": PASSWORD,
                }
            ],
            "submit_after_fill": True,
        },
    )

    assert refused.status_code == 422
    assert PASSWORD not in refused.text and EMAIL not in refused.text
    assert title(service) == "Sign in to Acme"
