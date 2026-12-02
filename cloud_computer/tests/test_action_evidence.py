"""A changed form cannot be dispatched using a previously checked scope digest, nor a page whose
protected field was filled while its evidence was being looked at."""

from typing import Any
from uuid import uuid4

import httpx
import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from cloud_computer.action_evidence import SCRIPT
from tests import page_view
from tests.conftest import ASKER, apply_page_change
from tests.test_private_fill import OWNER, PASSWORD, fill, opened

TAKE_OVER = (
    "This page contains filled credential or payment fields. "
    "Use Take over to handle private input, then explicitly Hand back."
)
FILLED_BY_THE_PAGE = "typed-by-the-page-317"


def fill_password_on_look(monkeypatch: pytest.MonkeyPatch, look: int) -> list[int]:
    """The page fills its password field just as evidence's `look`-th look at the target starts
    (counted from 1), as a site's own script might; returns the looks seen so far."""
    send = CDPClient.send_raw
    looks: list[int] = []

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if method == "Runtime.callFunctionOn" and SCRIPT in str(
            (params or {}).get("functionDeclaration")
        ):
            looks.append(len(looks) + 1)
            if len(looks) == look:
                await send(
                    client,
                    "Runtime.evaluate",
                    {
                        "expression": "document.querySelector('#password').value = "
                        f"'{FILLED_BY_THE_PAGE}'"
                    },
                    session_id,
                )
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    return looks


def open_next_step(service: TestClient, pages: str) -> tuple[int, str]:
    pressed = uuid4().hex
    page = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/password-next-step.html?pressed={pressed}"},
    ).json()
    return page_view.ref(page["snapshot"], "button", "Next step"), pressed


@pytest.mark.parametrize(
    ("control", "label"), [("monthly", "Pay monthly"), ("annually", "Pay annually")]
)
def test_billing_controls_report_their_explicit_accessible_labels(
    service: TestClient, pages: str, control: str, label: str
) -> None:
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/billing-controls.html"}
    ).json()
    found = page_view.ref(page["snapshot"], "radio", label)
    evidence = service.post("/browser/evidence", json={**ASKER, "ref": found}).json()["context"]
    assert evidence["label"] == label
    assert evidence["type"] == "radio"
    assert evidence["group"] == "Billing frequency"


def test_action_checks_the_live_form_again_before_clicking(service: TestClient, pages: str) -> None:
    owner = {"session_id": "verified-action", "task_id": "verified-action", "trigger": "chat"}
    page = service.post(
        "/browser/navigate", json={**owner, "url": pages + "/verified-action.html"}
    ).json()

    button = page_view.ref(page["snapshot"], "button", "Save lead")
    evidence = service.post("/browser/evidence", json={**owner, "ref": button}).json()
    assert evidence["context"]["fields"][0]["value"] == "Alice"
    assert (
        service.post(
            "/browser/type",
            json={
                **owner,
                "ref": page_view.ref(page["snapshot"], "textbox", "Name"),
                "text": "Bob",
            },
        ).status_code
        == 200
    )
    rejected = service.post(
        "/browser/click", json={**owner, "ref": button, "expected_evidence": evidence["digest"]}
    )
    assert rejected.status_code == 409
    assert "No change yet" in service.post("/browser/snapshot", json=owner).json()["snapshot"]


def test_drag_checks_both_endpoints_before_input(service: TestClient, pages: str) -> None:
    page = service.post("/browser/navigate", json={**ASKER, "url": pages + "/drag.html"}).json()

    def ref(element: str) -> int:
        return page_view.ref(page["snapshot"], "div", identity=element)

    source, target = ref("a"), ref("b")
    response = service.post("/browser/evidence", json={**ASKER, "ref": source, "target": target})
    assert response.status_code == 200, response.text
    evidence = response.json()
    assert evidence["context"]["source"]["label"] == "A"
    assert evidence["context"]["target"]["label"] == "B"
    assert (
        service.post(
            "/browser/click",
            json={**ASKER, "ref": page_view.ref(page["snapshot"], "button", "Rename destination")},
        ).status_code
        == 200
    )
    refused = service.post(
        "/browser/drag",
        json={**ASKER, "ref": source, "target": target, "expected_evidence": evidence["digest"]},
    )
    assert refused.status_code == 409, refused.text
    assert service.post("/browser/snapshot", json=ASKER).json()["title"] == "Columns"


def test_action_evidence_omits_hidden_form_tokens(service: TestClient, pages: str) -> None:
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/sign-in-with-tokens.html"}
    )
    assert page.status_code == 200, page.text
    button = page_view.ref(page.json()["snapshot"], "button")
    evidence = service.post("/browser/evidence", json={**ASKER, "ref": button})
    assert evidence.status_code == 200, evidence.text
    fields = evidence.json()["context"]["fields"]
    assert {field["name"] for field in fields} == {"login", "password"}
    assert "8bX2c9Qw0tR7mF3kL1pZaN6vY4sH0eU2iO9gT5jK3lB7nM1qW8xE4rC6yD0fV2hA" not in evidence.text

    found = service.post(
        "/browser/find",
        json={**ASKER, "selector": "input", "attributes": ["name", "value"]},
    )
    assert found.status_code == 200, found.text
    assert "authenticity_token" not in found.text
    assert "timestamp_secret" not in found.text

    invalid = service.post(
        "/browser/find",
        json={**ASKER, "selector": "input), input[type=hidden]/*", "attributes": ["value"]},
    )
    assert invalid.status_code == 400, invalid.text
    assert "8bX2c9Qw0tR7mF3kL1pZaN6vY4sH0eU2iO9gT5jK3lB7nM1qW8xE4rC6yD0fV2hA" not in invalid.text

    for selector in ["input/*", "input/*x", ":is(input/*"]:
        recovered = service.post(
            "/browser/find",
            json={**ASKER, "selector": selector, "attributes": ["name", "value"]},
        )
        assert recovered.status_code == 200, recovered.text
        assert "authenticity_token" not in recovered.text
        assert "timestamp_secret" not in recovered.text
        assert (
            "8bX2c9Qw0tR7mF3kL1pZaN6vY4sH0eU2iO9gT5jK3lB7nM1qW8xE4rC6yD0fV2hA" not in recovered.text
        )


# The source covered once the pointer reaches it; the drop column covered then (re-review of
# PR #261: only the source was checked again after the glide).
@pytest.mark.parametrize("covers", ["hover-cover=a", "reach-covers=b"])
def test_drag_refuses_an_end_covered_once_the_pointer_reaches_the_source(
    service: TestClient, pages: str, covers: str
) -> None:
    opened = service.post("/browser/navigate", json={**ASKER, "url": f"{pages}/drag.html?{covers}"})
    assert opened.status_code == 200, opened.text
    snapshot = opened.json()["snapshot"]

    def ref(element: str) -> int:
        return page_view.ref(snapshot, "div", identity=element)

    refused = service.post("/browser/drag", json={**ASKER, "ref": ref("a"), "target": ref("b")})

    observed = service.post("/browser/snapshot", json=ASKER)
    assert "Pointer presses: 0; drag starts: 0" in observed.json()["snapshot"]
    assert refused.status_code == 400, refused.text


@pytest.mark.parametrize("covered", ["a", "b"])
def test_drag_refuses_an_obscured_endpoint_before_pressing_anywhere(
    service: TestClient, pages: str, page_signal: str, covered: str
) -> None:
    opened = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/drag.html?cover={covered}&change={page_signal}"},
    )
    assert opened.status_code == 200, opened.text
    snapshot = opened.json()["snapshot"]

    def ref(element: str) -> int:
        return page_view.ref(snapshot, "div", identity=element)

    source, target = ref("a"), ref("b")
    evidence = service.post("/browser/evidence", json={**ASKER, "ref": source, "target": target})
    assert evidence.status_code == 200, evidence.text
    apply_page_change(pages, page_signal)
    refused = service.post(
        "/browser/drag",
        json={
            **ASKER,
            "ref": source,
            "target": target,
            "expected_evidence": evidence.json()["digest"],
        },
    )
    observed = service.post("/browser/snapshot", json=ASKER)
    assert observed.status_code == 200, observed.text
    assert "Pointer presses: 0; drag starts: 0" in observed.json()["snapshot"]
    assert refused.status_code == 400, refused.text
    assert observed.json()["title"] == "Columns"


def test_a_field_filled_while_evidence_looks_is_refused_before_anything_is_released(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    button, _ = open_next_step(service, pages)
    looks = fill_password_on_look(monkeypatch, 1)

    refused = service.post("/browser/evidence", json={**ASKER, "ref": button})

    assert looks == [1], "Evidence must have looked at the target once."
    assert refused.status_code == 409, refused.text
    assert refused.json() == {"error": TAKE_OVER, "fields": "filled"}
    assert FILLED_BY_THE_PAGE not in refused.text


@pytest.mark.parametrize(
    ("look", "moment"), [(1, "before the pointer moves"), (2, "just before the press")]
)
def test_a_field_filled_while_a_click_checks_its_evidence_stops_the_press(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch, look: int, moment: str
) -> None:
    button, pressed = open_next_step(service, pages)
    digest = service.post("/browser/evidence", json={**ASKER, "ref": button}).json()["digest"]
    looks = fill_password_on_look(monkeypatch, look)

    refused = service.post(
        "/browser/click", json={**ASKER, "ref": button, "expected_evidence": digest}
    )

    assert looks == list(range(1, look + 1)), f"The click must have checked {moment}."
    assert refused.status_code == 409, refused.text
    assert refused.json() == {"error": TAKE_OVER, "fields": "filled"}
    assert FILLED_BY_THE_PAGE not in refused.text
    assert httpx.get(f"{pages}/page-signals/{pressed}").text == "wait", "The button was pressed."


def password_evidence(service: TestClient, button: int) -> list[str]:
    evidence = service.post("/browser/evidence", json={**OWNER, "ref": button})
    assert evidence.status_code == 200, evidence.text
    fields = evidence.json()["context"]["fields"]
    return [field["value"] for field in fields if field["type"] == "password"]


def test_a_secret_field_atlas_filled_is_in_evidence_as_filled_with_its_value_hidden(
    service: TestClient, pages: str
) -> None:
    # Grok Bot's driver: value="<redacted>" for a secret field holding anything, none for an
    # empty one (sand-browser-driver.mjs:1686-1702).
    page = opened(service, f"{pages}/private-login.html")
    button = page_view.ref(str(page["snapshot"]), "button", "Sign in")
    empty = password_evidence(service, button)

    fill(
        service,
        pages,
        {"id": "password", "kind": "password", "target": {"label": "Password"}, "value": PASSWORD},
    )

    assert empty == [""]
    assert password_evidence(service, button) == ["<redacted>"]
