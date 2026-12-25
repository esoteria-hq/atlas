"""A direct spoken control goes through normal permission, action and observation steps."""

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_compose_picture import PICTURE
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import blocked, review
from tests.fakes.side_calls import is_side_call

APP: Json = {
    "name": "Paper",
    "pid": 412,
    "bundle_id": "invalid.atlas.test",
    "active": True,
    "hidden": False,
    "checks_bundle_id": True,
}
WIN = {"id": 17, "title": "Check list", "x": 30, "y": 40, "width": 480, "height": 350}
PARAMS = {"front_only": True, "pid": 412, "expected_bundle_id": APP["bundle_id"], "window": 17}
ITEM = {
    "id": 6,
    "role": "AXCheckBox",
    "title": "Dark theme",
    "value": 0.0,
    "enabled": True,
    "frame": {"x": 18, "y": 72, "width": 96, "height": 28},
}
BEFORE = {
    "app": APP,
    "window": WIN,
    "scale": 1.0,
    "windows": [WIN],
    "snapshot": "before",
    "elements": [ITEM],
    "truncated": False,
}
PRESS = {
    "device_id": "here",
    "instruction": "Check the dark theme checkbox in Paper and confirm that it is checked.",
    "front_window": {"pid": 412, "window_id": 17, "bundle_id": APP["bundle_id"]},
    "screen": {"app": "Paper", "title": WIN["title"], "image": PICTURE},
}


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def test_press_use_grant_click_and_verify(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        ask = mac.next_ask()
        assert ask["method"] == "apps.list"
        mac.answer(ask, {"apps": [APP]})
        card = card_of(rpc.events_until_complete())
        assert card["kind"] == "mac_app.use"
        assert mac.asks_nothing_for(0.05)
        decide(rpc, card, "approve")
        read = mac.next_ask()
        assert (
            read["method"] == "apps.state"
            and {k: v for k, v in read["params"].items() if v is not None} == PARAMS
        )
        mac.answer(read, BEFORE)
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        assert {k: v for k, v in click["params"].items() if v is not None} == {
            **PARAMS,
            "element": 6,
            "snapshot": "before",
        }
        mac.answer(click, {"via": "ax_press"})
        verify = mac.next_ask()
        assert (
            verify["method"] == "apps.state"
            and {k: v for k, v in verify["params"].items() if v is not None} == PARAMS
        )
        mac.answer(verify, {**BEFORE, "snapshot": "after", "elements": [{**ITEM, "value": 1}]})
        result = rpc.events_until_complete()[-1]["payload"]
        assert result["text"] == "Dark theme is checked."
        assert result["acted"] and not result["to_type"]
        assert mac.asks_nothing_for(0.05)


def request_grant(mac: FakeMac, rpc: Rpc) -> Json:
    rpc.call("compose.submit", PRESS)
    listed = mac.next_ask()
    assert listed["method"] == "apps.list"
    mac.answer(listed, {"apps": [APP]})
    grant = card_of(rpc.events_until_complete())
    assert grant["kind"] == "mac_app.use"
    return grant


def state(mac: FakeMac, rpc: Rpc, data: Json) -> None:
    grant = request_grant(mac, rpc)
    decide(rpc, grant, "approve")
    read = mac.next_ask()
    assert read["method"] == "apps.state"
    mac.answer(read, data)


def test_a_denied_app_grant_stops_the_press(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant = request_grant(mac, rpc)
        decide(rpc, grant, "dismiss")
        assert mac.asks_nothing_for(0.15)


@pytest.mark.parametrize("manual", [True, False])
@pytest.mark.parametrize("approve", [True, False])
def test_an_action_card_waits_for_its_own_decision(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    approve: bool,
    manual: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if manual:
        # The default reviewer would allow it. Explicit confirmation must still hold it.
        monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    else:
        review(fake_openai, blocked("Review this change.", None))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        pending = rpc.events_until_complete()
        held = card_of(pending)
        assert held["kind"] == "auto_review.action"
        assert "Review the click" in pending[-1]["payload"]["text"]
        assert held["body"]["resumes_voice_click"] is True
        assert held["click_only"] is False
        details = held["body"]["auto_review"]["lines"]
        assert {line["label"]: line["value"] for line in details}.items() >= {
            "Control": "Dark theme",
            "App": "Paper",
        }.items()
        if manual:
            import json
            from contextlib import closing

            from atlas.store.db import connect

            with closing(connect()) as db:
                data = db.execute(
                    "SELECT payload FROM approvals WHERE id=?", (held["id"],)
                ).fetchone()
            payload = json.loads(data[0])
            assert payload["device_id"] == "here"
            assert payload["context"]["target"]["title"] == "Dark theme"
            assert payload["arguments"]["snapshot"] == "before"
        assert mac.asks_nothing_for(0.05)
        decide(rpc, held, "approve" if approve else "dismiss")
        if approve:
            click = mac.next_ask()
            assert click["method"] == "apps.click"
            assert {k: v for k, v in click["params"].items() if v is not None} == {
                **PARAMS,
                "snapshot": "before",
                "element": 6,
                "tell_unconfirmed": True,
            }
            mac.answer(click, {"via": "ax_press"})
            read = mac.next_ask()
            assert read["method"] == "apps.state"
            assert {k: v for k, v in read["params"].items() if v is not None} == PARAMS
            mac.answer(read, {**BEFORE, "snapshot": "after", "elements": [{**ITEM, "value": 1.0}]})
            assert rpc.events_until_complete()[-1]["payload"]["text"] == "Dark theme is checked."
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize(
    "change",
    [
        {"window": {**WIN, "id": 18}},
        {"app": {**APP, "bundle_id": "invalid.other"}},
        {"app": {**APP, "active": False}},
        {"truncated": True},
        {"elements": [ITEM, {**ITEM, "id": 99}]},
        {"elements": [{**ITEM, "enabled": False}]},
        {"elements": [{k: v for k, v in ITEM.items() if k != "enabled"}]},
        {"elements": [{**ITEM, "value": 2}]},
        {"elements": [{**ITEM, "value": 1}]},
        {"elements": [{**ITEM, "role": "AXButton"}]},
    ],
)
def test_no_blind_click(client: TestClient, rpc: Rpc, change: Json) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, {**BEFORE, **change})
        reply = rpc.events_until_complete()[-1]["payload"]
        assert reply["text"] and not reply["to_type"]
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize(
    "after",
    [
        {**BEFORE, "elements": [{**ITEM, "value": 1}]},
        {
            **BEFORE,
            "snapshot": "after",
            "elements": [{**ITEM, "value": 1}],
            "window": {**WIN, "id": 99},
        },
    ],
)
def test_bad_confirmation_never_clicks_twice(client: TestClient, rpc: Rpc, after: Json) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        mac.answer(click, {"via": "ax_press"})
        read = mac.next_ask()
        assert read["method"] == "apps.state"
        mac.answer(read, after)
        reply = rpc.events_until_complete()[-1]["payload"]
        assert reply["text"] and reply["text"] != "Dark theme is checked."
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("shows", [2, 4, None])
def test_a_slow_app_is_read_again_and_never_clicked_again(
    client: TestClient, rpc: Rpc, shows: int | None
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        mac.answer(click, {"via": "ax_press"})
        for reading in range(1, (shows or 4) + 1):
            read = mac.next_ask()
            assert read["method"] == "apps.state"
            item = {**ITEM, "value": 1.0 if reading == shows else 0.0}
            mac.answer(read, {**BEFORE, "snapshot": f"after-{reading}", "elements": [item]})
        assert rpc.events_until_complete()[-1]["payload"]["text"] == (
            "Dark theme is checked."
            if shows
            else "I clicked Dark theme, but it still looks unchecked. Check it before trying again."
        )
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize(
    ("title", "said"),
    [
        ("Check list — Edited", "Dark theme is checked."),
        ("• Check list", "Dark theme is checked."),
        ("Inbox", "I couldn’t verify that control. Check the app before trying again."),
        ("", "I couldn’t verify that control. Check the app before trying again."),
    ],
)
def test_a_click_may_mark_the_windows_title_but_not_change_its_document(
    client: TestClient, rpc: Rpc, title: str, said: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        state(mac, rpc, BEFORE)
        mac.answer(mac.next_ask(), {"via": "ax_press"})
        after = {**BEFORE, "snapshot": "after", "window": {**WIN, "title": title}}
        mac.answer(mac.next_ask(), {**after, "elements": [{**ITEM, "value": 1}]})
        assert rpc.events_until_complete()[-1]["payload"]["text"] == said
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("why", ["truncated", "missing", "another_app", "button_title"])
def test_a_control_it_cannot_tell_apart_goes_to_the_model(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, why: str
) -> None:
    fake_openai.fallback_reply("[to read]\nMODEL", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        if why in ("another_app", "button_title"):
            words = (
                "Check the Dark theme checkbox in Preview."
                if why == "another_app"
                else "Press the Next button."
            )
            screen: Json = {"app": "Paper", "title": "Order and pay", "image": PICTURE}
            rpc.call("compose.submit", {**PRESS, "instruction": words, "screen": screen})
        else:
            change: Json = {"truncated": True} if why == "truncated" else {"elements": []}
            state(mac, rpc, {**BEFORE, **change})
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "MODEL"
        assert mac.asks_nothing_for(0.05)


def test_revoke_while_click_is_waiting_cannot_execute(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store import mac_app_grants
    from atlas.store.db import connect

    with closing(connect()) as db:
        mac_app_grants.always_allow(db, APP["bundle_id"], APP["name"], "initial", now=0)
    review(fake_openai, blocked("Check with the user.", None))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        mac.answer(mac.next_ask(), {"apps": [APP]})
        mac.answer(mac.next_ask(), BEFORE)
        held = card_of(rpc.events_until_complete())
        assert held["kind"] == "auto_review.action"
        rpc.call("mac_app_grants.remove", {"bundle_id": APP["bundle_id"]})
        decide(rpc, held, "approve")
        assert mac.asks_nothing_for(0.35)


def test_front_settles_without_an_extra_click(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        for active in (False, False, True):
            ask = mac.next_ask()
            assert ask["method"] == "apps.list"
            mac.answer(ask, {"apps": [{**APP, "active": active}]})
        grant = card_of(rpc.events_until_complete())
        assert grant["kind"] == "mac_app.use"
        decide(rpc, grant, "dismiss")
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize("shift", ["another", "replaced", "none", "hidden"])
def test_never_take_focus_after_a_switch(client: TestClient, rpc: Rpc, shift: str) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        for _ in range(4 if shift == "none" else 1):
            ask = mac.next_ask()
            assert ask["method"] == "apps.list"
            target = {**APP, "active": False, "hidden": shift == "hidden"}
            if shift == "replaced":
                target["bundle_id"] = "invalid.other"
            apps = [target]
            if shift == "another":
                apps.append({**APP, "pid": 499, "bundle_id": "invalid.other"})
            mac.answer(ask, {"apps": apps})
        result = rpc.events_until_complete()[-1]["payload"]
        assert "stopped" in result["text"]
        assert mac.asks_nothing_for(0.1)


def test_repeated_named_presses_never_wait_for_a_history_summary(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real third press waited on a summary even though the model would never be called."""
    from atlas.harness.compression import Compressor

    planned: list[str] = []

    def track(_self: Compressor, session_id: str, **_kwargs: object) -> None:
        planned.append(session_id)

    monkeypatch.setattr(Compressor, "plan", track)
    monkeypatch.setattr(Compressor, "plan_early", track)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        for _ in range(3):
            state(mac, rpc, {**BEFORE, "elements": [{**ITEM, "value": 1}]})
            assert (
                rpc.events_until_complete()[-1]["payload"]["text"]
                == "Dark theme is already checked."
            )
            assert mac.asks_nothing_for(0.05)
    from contextlib import closing

    from atlas.store.db import connect

    with closing(connect()) as db:
        presses = db.execute("SELECT session_id FROM tasks WHERE trigger='compose'").fetchall()
    assert len(presses) == 3
    assert {row[0] for row in presses}.isdisjoint(planned)


@pytest.mark.parametrize(
    "words",
    [
        "And check the Dark theme checkbox.",
        "An check the Dark theme check box.",
        "Please don’t check the Dark theme checkbox.",
        "Do not clear the Dark theme checkbox.",
        "Never turn on the Dark theme checkbox.",
    ],
)
def test_unclear_or_negated_checkbox_never_reaches_a_model_or_device(
    client: TestClient,
    rpc: Rpc,
    words: str,
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": words})
        result = rpc.events_until_complete()[-1]["payload"]
        assert "left the checkbox alone" in result["text"]
        assert not result["to_type"] and not result["acted"]
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize(
    ("app", "bundle"),
    [
        ("Atlas Voice Canary", "example.lab"),
        ("Preview", "ai.esoteria.atlas.voicecanary"),
        ("Preview", "AI.ESOTERIA.ATLAS.Dev"),
    ],
)
def test_voice_cannot_click_an_atlas_build(
    client: TestClient, rpc: Rpc, app: str, bundle: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        press = {
            **PRESS,
            "instruction": "Check the dark theme checkbox.",
            "screen": {"app": app, "title": WIN["title"], "image": PICTURE},
            "front_window": {"pid": 412, "window_id": 17, "bundle_id": bundle},
        }
        rpc.call("compose.submit", press)
        assert mac.asks_nothing_for(0.25)
        result = rpc.events_until_complete()[-1]["payload"]
        assert "couldn’t verify" in result["text"]
        assert not result["to_type"] and not result["acted"]
