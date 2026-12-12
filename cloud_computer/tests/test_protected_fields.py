"""Credential fields require human control even when the agent calls TypeIntoElement."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cdp_use import CDPClient
from fastapi.testclient import TestClient

from tests import page_view
from tests.conftest import ASKER, PRODUCTION_BUDGET, apply_page_change, service_on


@pytest.fixture
def service(data_dir: Path) -> Iterator[TestClient]:
    with service_on(data_dir, give_up_after=10) as client:
        yield client


def test_public_pricing_with_a_cross_origin_widget_is_readable(
    service: TestClient, pages: str
) -> None:
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/public-embedded-frame.html"}
    )
    assert page.status_code == 200, page.json()
    assert "Starter: $14" in page.json()["snapshot"]
    assert service.post("/browser/picture", json=ASKER).status_code == 200


def test_a_document_still_being_parsed_is_not_released(service: TestClient, pages: str) -> None:
    opened = service.post("/browser/navigate", json={**ASKER, "url": pages + "/half-page"})
    assert opened.status_code != 200 and "Standard: $14" not in opened.text
    page = service.post("/browser/snapshot", json=ASKER)
    assert page.status_code == 409, page.json()
    assert "A frame is still loading." in page.json()["error"]
    assert "Standard: $14" not in page.text


@pytest.mark.parametrize("file", ["pricing.html", "filled-credential.html"])
def test_a_transient_chrome_frame_failure_restarts_the_entire_privacy_check(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch, file: str
) -> None:
    send = CDPClient.send_raw
    interrupted = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal interrupted
        if (
            method == "Page.createIsolatedWorld"
            and params
            and params.get("worldName") == "atlas-credential-check"
            and not interrupted
        ):
            interrupted = True
            raise RuntimeError("Cannot find frame with given id")
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    page = service.post("/browser/navigate", json={**ASKER, "url": pages + "/" + file})
    assert interrupted, "The external Chrome transport fault must have occurred."
    if file == "pricing.html":
        assert page.status_code == 200, page.json()
        assert "$40 per seat each month" in page.json()["snapshot"]
    else:
        assert page.status_code == 409
        assert "snapshot" not in page.json()
        assert "935824" not in page.text


def test_an_unverifiable_widget_is_not_reported_as_a_sign_in_requirement(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if method == "DOM.resolveNode" and params and "executionContextId" in params:
            raise RuntimeError("Cannot inspect the private-shadow root")
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/closed-credential.html"}
    )
    assert page.status_code == 409
    assert "could not verify" in page.json()["error"].lower()
    assert "sign-in" not in page.json()["error"].lower()
    assert "private-shadow" not in page.text


def test_credentials_appearing_during_capture_never_reach_the_caller(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    filled = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal filled
        if method == "DOMSnapshot.captureSnapshot" and not filled:
            result = await send(
                client,
                "Runtime.evaluate",
                {
                    "expression": "(() => { const field = document.querySelector('input'); "
                    "if (!field) return false; field.value = 'private-during-capture'; "
                    "return true; })()",
                    "returnByValue": True,
                },
                session_id,
            )
            filled = result.get("result", {}).get("value") is True
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/empty-credential.html"}
    )
    assert filled, "The external browser must have received the synthetic private input."
    assert page.status_code == 409
    assert "snapshot" not in page.json()
    assert "private-during-capture" not in page.text


@pytest.mark.parametrize(
    "file", ["filled-credential.html", "filled-card.html", "closed-credential.html"]
)
def test_cross_origin_protected_widgets_still_refuse_capture(
    service: TestClient, pages: str, file: str
) -> None:
    page = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/protected-embedded-frame.html?file={file}"},
    )
    assert page.status_code == 409
    for path in ["/browser/snapshot", "/browser/picture", "/browser/evidence"]:
        result = service.post(path, json=ASKER)
        assert result.status_code == 409
        assert not any(secret in result.text for secret in ["935824", "42424242", "private-shadow"])


def test_a_public_cross_origin_frame_navigating_to_private_input_blocks_further_capture(
    service: TestClient, pages: str, page_signal: str
) -> None:
    opened = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/changing-public-frame.html?change={page_signal}"},
    )
    assert opened.status_code == 200, opened.json()

    apply_page_change(pages, page_signal)

    for path in ["/browser/snapshot", "/browser/picture", "/browser/evidence"]:
        result = service.post(path, json=ASKER)
        assert result.status_code == 409
        assert "935824" not in result.text


def test_password_fields_cannot_be_filled_by_atlas(service: TestClient, pages: str) -> None:
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/empty-credential.html"}
    ).json()
    password = next(
        int(match.group(1))
        for line in page["snapshot"].splitlines()
        if "password" in line.lower() and (match := re.search(r"\[(\d+)\]", line))
    )
    response = service.post(
        "/browser/type", json={**ASKER, "ref": password, "text": "private-password"}
    )
    assert response.status_code == 409
    assert "take over" in response.json()["error"].lower()


def test_filled_credentials_never_enter_snapshots_or_pictures(
    service: TestClient, pages: str
) -> None:
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/filled-credential.html"}
    )
    assert page.status_code == 409
    assert "935824" not in page.text
    picture = service.post("/browser/picture", json=ASKER)
    assert picture.status_code == 409
    assert "jpeg" not in picture.json()


def test_a_page_holding_filled_private_fields_says_so_apart_from_other_refusals(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    armed = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal armed
        if armed:
            armed = False
            await send(
                client,
                "Runtime.evaluate",
                {"expression": "document.querySelector('input').value = 'filled-by-the-page'"},
                session_id,
            )
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    empty = pages + "/empty-credential.html"
    page = service.post("/browser/navigate", json={**ASKER, "url": empty})
    assert page.status_code == 200, page.text
    armed = True
    button = page_view.ref(str(page.json()["snapshot"]), "button", "Sign in")
    looked = service.post("/browser/evidence", json={**ASKER, "ref": button})
    filled = pages + "/filled-credential.html"
    opened = service.post("/browser/navigate", json={**ASKER, "url": filled})
    handed_back = service.post("/screen/hand-back", json={})

    for refused in (looked, opened, handed_back):
        assert refused.status_code == 409, refused.text
        assert refused.json()["fields"] == "filled", refused.text


def test_custom_frames_and_revealed_credentials_disable_all_model_capture(
    service: TestClient, pages: str
) -> None:
    owner = {
        "session_id": "credential-surfaces",
        "task_id": "credential-surfaces",
        "trigger": "chat",
    }
    response = service.post(
        "/browser/navigate", json={**owner, "url": pages + "/credential-surfaces.html"}
    )
    assert response.status_code == 409
    for path in ["/browser/snapshot", "/browser/picture", "/browser/evidence"]:
        result = service.post(path, json=owner)
        assert result.status_code == 409
        assert "private-" not in result.text


def test_card_fields_are_protected_like_credentials(service: TestClient, pages: str) -> None:
    owner = {"session_id": "card-surfaces", "task_id": "card-surfaces", "trigger": "chat"}
    page = service.post("/browser/navigate", json={**owner, "url": pages + "/checkout.html"})
    for field in ("Card number", "Expiry (MM / YY)", "CVC"):
        ref = page_view.ref(page.json()["snapshot"], "textbox", field)
        typed = service.post(
            "/browser/type", json={**owner, "ref": ref, "text": "4242424242424242"}
        )
        assert typed.status_code == 409, field
        assert "take over" in typed.json()["error"].lower()

    filled = service.post("/browser/navigate", json={**owner, "url": pages + "/filled-card.html"})
    assert filled.status_code == 409
    for path in ["/browser/snapshot", "/browser/picture", "/browser/evidence"]:
        result = service.post(path, json=owner)
        assert result.status_code == 409
        assert "4242" not in result.text


@pytest.mark.parametrize("kind", ["srcdoc", "blank"])
def test_inherited_frames_keep_readable_same_origin_children(
    service: TestClient, pages: str, kind: str
) -> None:
    response = service.post(
        "/browser/navigate",
        json={**ASKER, "url": f"{pages}/nested-readable-frame.html?kind={kind}"},
    )
    assert response.status_code == 200, response.json()
    assert "Open the report" in response.json()["snapshot"]


def test_stalled_chrome_privacy_inspection_releases_the_task_without_capturing_content(
    data_dir: Path, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import time

    with service_on(data_dir, give_up_after=PRODUCTION_BUDGET) as client:
        assert (
            client.post(
                "/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"}
            ).status_code
            == 200
        )
        send = CDPClient.send_raw

        async def chrome(
            client: CDPClient,
            method: str,
            params: dict[str, Any] | None = None,
            session_id: str | None = None,
        ) -> dict[str, Any]:
            if (
                method == "Page.createIsolatedWorld"
                and params
                and params.get("worldName") == "atlas-credential-check"
            ):
                await asyncio.Event().wait()
            return await send(client, method, params, session_id)

        with monkeypatch.context() as fault:
            fault.setattr(CDPClient, "send_raw", chrome)
            started = time.monotonic()
            response = client.post("/browser/evidence", json=ASKER)
            elapsed = time.monotonic() - started
        assert elapsed < 2 * PRODUCTION_BUDGET
        assert response.status_code == 409
        assert "did not finish in time" in response.json()["error"]
        assert "snapshot" not in response.json()
        assert "$40" not in response.text
        assert client.get("/activity").status_code == 200
        assert client.post("/browser/snapshot", json=ASKER).status_code == 200


def test_a_sign_in_page_with_page_filled_hidden_tokens_is_not_filled_credentials(
    service: TestClient, pages: str
) -> None:
    # GitHub's sign-in page fills its own hidden authenticity_token and timestamp_secret fields.
    owner = {**ASKER, "task_id": "sign-in"}
    page = service.post(
        "/browser/navigate", json={**owner, "url": pages + "/sign-in-with-tokens.html"}
    )
    assert page.status_code == 200, page.json()
    assert "8bX2c9Qw" not in page.text
    taken = service.post("/screen/take-over", json={"task_id": "sign-in"})
    assert taken.status_code == 200, taken.json()
    back = service.post("/screen/hand-back", json={"task_id": "sign-in"})
    assert back.status_code == 200, back.json()


def test_a_page_refused_for_its_frames_does_not_keep_the_next_page_from_opening(
    service: TestClient, pages: str
) -> None:
    crowded = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/many-frames.html?count=70"}
    )
    assert crowded.status_code == 409, crowded.text
    assert "unusually large frame set" in crowded.json()["error"]

    for _ in range(2):
        page = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
        assert page.status_code == 200, page.text
        assert "$40 per seat each month" in page.json()["snapshot"]


def test_a_page_of_other_sites_frames_just_under_the_cap_is_readable(
    service: TestClient, pages: str
) -> None:
    page = service.post(
        "/browser/navigate",
        json={**ASKER, "url": pages + "/many-frames.html?count=40&site=other"},
    )
    assert page.status_code == 200, page.text
    assert "A page of many frames" in page.json()["snapshot"]


def test_input_on_a_page_holding_a_filled_password_is_still_refused(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    armed = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal armed
        if armed and session_id:
            armed = False
            await send(
                client,
                "Runtime.evaluate",
                {"expression": "document.querySelector('input').value = 'typed-by-the-user'"},
                session_id,
            )
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/empty-credential.html"}
    )
    assert page.status_code == 200, page.text
    button = page_view.ref(str(page.json()["snapshot"]), "button", "Sign in")
    armed = True
    clicked = service.post("/browser/click", json={**ASKER, "ref": button})
    pressed = service.post("/browser/press", json={**ASKER, "key": "Enter"})
    scripted = service.post(
        "/browser/navigate",
        json={
            **ASKER,
            "url": "javascript:void(location.href = '/contact.html?' + "
            "document.querySelector('input').value)",
        },
    )

    for refused in (clicked, pressed, scripted):
        assert refused.status_code == 409, refused.text
        assert refused.json()["fields"] == "filled", refused.text
        assert "typed-by-the-user" not in refused.text


def test_going_back_or_forward_from_a_refused_page_checks_only_where_it_lands(
    service: TestClient, pages: str
) -> None:
    pricing = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
    assert pricing.status_code == 200, pricing.text

    crowded = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/many-frames.html?count=70"}
    )
    assert crowded.status_code == 409, crowded.text
    assert "unusually large frame set" in crowded.json()["error"]

    back = service.post("/browser/back", json=ASKER)
    assert back.status_code == 200, back.text
    assert "$40 per seat each month" in back.json()["snapshot"]

    forward_refused = service.post("/browser/history", json={**ASKER, "action": "forward"})
    assert forward_refused.status_code == 409, forward_refused.text
    assert "unusually large frame set" in forward_refused.json()["error"]

    again = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
    assert again.status_code == 200, again.text
    back_refused = service.post("/browser/back", json=ASKER)
    assert back_refused.status_code == 409, back_refused.text
    assert "unusually large frame set" in back_refused.json()["error"]

    forward_safe = service.post("/browser/history", json={**ASKER, "action": "forward"})
    assert forward_safe.status_code == 200, forward_safe.text
    assert "$40 per seat each month" in forward_safe.json()["snapshot"]

    filled = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/filled-credential.html"}
    )
    assert filled.status_code == 409, filled.text
    assert filled.json()["fields"] == "filled", filled.text
    assert "935824" not in filled.text

    left_filled = service.post("/browser/back", json=ASKER)
    assert left_filled.status_code == 200, left_filled.text
    assert "$40 per seat each month" in left_filled.json()["snapshot"]
    assert "935824" not in left_filled.text

    returned_filled = service.post("/browser/history", json={**ASKER, "action": "forward"})
    assert returned_filled.status_code == 409, returned_filled.text
    assert returned_filled.json()["fields"] == "filled", returned_filled.text
    assert "935824" not in returned_filled.text


def test_refresh_on_a_page_holding_a_filled_password_is_refused_without_reloading(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    send = CDPClient.send_raw
    armed = False
    reloaded = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal armed, reloaded
        if method == "Page.reload":
            reloaded = True
        if armed and session_id:
            armed = False
            await send(
                client,
                "Runtime.evaluate",
                {"expression": "document.querySelector('input').value = 'typed-by-the-user'"},
                session_id,
            )
        return await send(client, method, params, session_id)

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    page = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/empty-credential.html"}
    )
    assert page.status_code == 200, page.text

    armed = True
    refreshed = service.post("/browser/history", json={**ASKER, "action": "refresh"})
    assert not armed
    assert refreshed.status_code == 409, refreshed.text
    assert refreshed.json()["fields"] == "filled", refreshed.text
    assert "typed-by-the-user" not in refreshed.text
    assert not reloaded

    still_filled = service.post("/browser/snapshot", json=ASKER)
    assert still_filled.status_code == 409, still_filled.text
    assert still_filled.json()["fields"] == "filled", still_filled.text
    assert "typed-by-the-user" not in still_filled.text


def test_switching_tabs_away_from_a_refused_page_checks_only_the_tab_it_switches_to(
    service: TestClient, pages: str
) -> None:
    pricing = service.post("/browser/navigate", json={**ASKER, "url": pages + "/pricing.html"})
    assert pricing.status_code == 200, pricing.text

    crowded = service.post(
        "/browser/navigate",
        json={**ASKER, "url": pages + "/many-frames.html?count=70", "new_tab": True},
    )
    assert crowded.status_code == 409, crowded.text
    assert "unusually large frame set" in crowded.json()["error"]

    to_pricing = service.post("/browser/tabs", json={**ASKER, "action": "switch", "tab": 1})
    assert to_pricing.status_code == 200, to_pricing.text
    assert "$40 per seat each month" in to_pricing.json()["page"]["snapshot"]

    to_crowded = service.post("/browser/tabs", json={**ASKER, "action": "switch", "tab": 2})
    assert to_crowded.status_code == 409, to_crowded.text
    assert "unusually large frame set" in to_crowded.json()["error"]


@pytest.mark.parametrize("mode", ["replace", "navigate"])
def test_a_public_page_with_rotating_ad_frames_is_still_readable(
    data_dir: Path, pages: str, mode: str
) -> None:
    # Two staggered slots at 400 ms swap an iframe every 200 ms (5x/s), exercising multi-pass
    # drift recovery without starving 32-frame CDP passes under 4-worker CI runner load.
    url = f"{pages}/changing-ad-frames.html?static=30&slots=2&every=400&mode={mode}"
    with service_on(data_dir, give_up_after=PRODUCTION_BUDGET) as client:
        opened = client.post("/browser/navigate", json={**ASKER, "url": url})
        assert opened.status_code == 200, opened.json()
        assert "Public article text" in opened.json()["snapshot"]
        snapshot = client.post("/browser/snapshot", json=ASKER)
        assert snapshot.status_code == 200, snapshot.json()
        assert "Public article text" in snapshot.json()["snapshot"]


def test_a_rotating_ad_frame_holding_a_filled_credential_is_still_refused(
    service: TestClient, pages: str
) -> None:
    url = (
        f"{pages}/changing-ad-frames.html"
        "?static=10&slots=2&every=160&mode=navigate&extra=filled-credential.html"
    )
    opened = service.post("/browser/navigate", json={**ASKER, "url": url})
    assert opened.status_code == 409, opened.text
    assert opened.json()["fields"] == "filled", opened.text
    assert "935824" not in opened.text
    snapshot = service.post("/browser/snapshot", json=ASKER)
    assert snapshot.status_code == 409, snapshot.text
    assert snapshot.json()["fields"] == "filled", snapshot.text
    assert "935824" not in snapshot.text


@pytest.mark.parametrize(
    "injection",
    [
        (
            "(() => {"
            "  const f = document.createElement('iframe');"
            '  f.srcdoc = \'<input type="password" value="935824">\';'
            "  document.body.appendChild(f);"
            "})()"
        ),
        (
            "(() => {"
            "  const host = document.createElement('div');"
            "  const root = host.attachShadow({mode: 'closed'});"
            '  root.innerHTML = \'<input type="password" value="935824">\';'
            "  document.body.appendChild(host);"
            "})()"
        ),
    ],
    ids=["iframe", "closed-shadow"],
)
def test_a_credential_surface_inserted_mid_privacy_check_is_refused(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch, injection: str
) -> None:
    opened = service.post(
        "/browser/navigate", json={**ASKER, "url": pages + "/public-embedded-frame.html"}
    )
    assert opened.status_code == 200, opened.text

    send = CDPClient.send_raw
    injected = False
    captured_snapshot = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal injected, captured_snapshot
        if method == "DOMSnapshot.captureSnapshot":
            captured_snapshot = True
        result = await send(client, method, params, session_id)
        if (
            not injected
            and method == "Runtime.callFunctionOn"
            and params
            and "frameCheck" in str(params.get("functionDeclaration", ""))
            and session_id
        ):
            injected = True
            await send(
                client,
                "Runtime.evaluate",
                {"expression": injection},
                session_id,
            )
        return result

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    snapshot = service.post("/browser/snapshot", json=ASKER)
    assert injected, "The mid-check surface injection must have occurred."
    assert not captured_snapshot, "The first privacy check must refuse before DOM snapshot capture."
    assert snapshot.status_code == 409, snapshot.text
    assert snapshot.json()["fields"] == "filled", snapshot.text
    assert "935824" not in snapshot.text


@pytest.mark.parametrize(
    ("page_path", "trigger_marker", "trigger_after", "mutation"),
    [
        (
            "/empty-credential.html",
            "return frameCheck(",
            1,
            (
                "(() => {"
                "  document.querySelector('input[type=\"password\"]').value = '935824';"
                "  const f = document.createElement('iframe');"
                "  f.src = `http://localhost:${location.port}/public-help.html?ad=1`;"
                "  document.body.appendChild(f);"
                "})()"
            ),
        ),
        (
            "/public-closed-shadow.html",
            "return closedRootCheck.apply",
            1,
            (
                "(() => {"
                '  root.innerHTML += \'<input id="pw" type="password">\';'
                "  root.getElementById('pw').value = '935824';"
                "  const f = document.createElement('iframe');"
                "  f.src = `http://localhost:${location.port}/public-help.html?ad=1`;"
                "  document.body.appendChild(f);"
                "})()"
            ),
        ),
        (
            "/public-blank-frame.html",
            "return frameCheck(",
            2,
            (
                "(() => {"
                "  const d = document.getElementById('blank').contentDocument;"
                "  d.open();"
                '  d.write(\'<input type="password" value="935824">\');'
                "  d.close();"
                "  const f = document.createElement('iframe');"
                "  f.src = `http://localhost:${location.port}/public-help.html?ad=1`;"
                "  document.body.appendChild(f);"
                "})()"
            ),
        ),
    ],
    ids=["top-frame", "closed-shadow", "same-origin-iframe-doc-write"],
)
def test_a_credential_filled_mid_privacy_check_during_ad_churn_is_refused_on_hand_back(
    service: TestClient,
    pages: str,
    monkeypatch: pytest.MonkeyPatch,
    page_path: str,
    trigger_marker: str,
    trigger_after: int,
    mutation: str,
) -> None:
    opened = service.post("/browser/navigate", json={**ASKER, "url": pages + page_path})
    assert opened.status_code == 200, opened.text

    send = CDPClient.send_raw
    seen = 0
    mutated = False

    async def chrome(
        client: CDPClient,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal seen, mutated
        result = await send(client, method, params, session_id)
        if (
            not mutated
            and method == "Runtime.callFunctionOn"
            and params
            and trigger_marker in str(params.get("functionDeclaration", ""))
            and session_id
        ):
            seen += 1
            if seen == trigger_after:
                mutated = True
                await send(
                    client,
                    "Runtime.evaluate",
                    {"expression": mutation},
                    session_id,
                )
        return result

    monkeypatch.setattr(CDPClient, "send_raw", chrome)
    handed_back = service.post("/screen/hand-back", json={})
    assert mutated, "The mid-check credential mutation must have occurred."
    assert handed_back.status_code == 409, handed_back.text
    assert handed_back.json()["fields"] == "filled", handed_back.text
    assert "935824" not in handed_back.text
