"""Independent reviews for two explicit, reversible voice targets in one window."""

import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_named_controls import APP, BEFORE, ITEM, PARAMS, PRESS
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_side_call

WORDS = "Turn on the dark theme checkbox, then turn off the music checkbox."
OTHER: Json = {
    **ITEM,
    "id": 8,
    "title": "Music",
    "frame": {"x": 18, "y": 117, "width": 96, "height": 28},
}
DONE = "Dark theme is checked. Music is unchecked."


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def screen(snapshot: str, first: int, second: int) -> Json:
    return {
        **BEFORE,
        "snapshot": snapshot,
        "elements": [{**ITEM, "value": first}, {**OTHER, "value": second}],
    }


def grant_pair(mac: FakeMac, rpc: Rpc, first: Json) -> None:
    rpc.call("compose.submit", {**PRESS, "instruction": WORDS})
    listed = mac.next_ask()
    assert listed["method"] == "apps.list"
    mac.answer(listed, {"apps": [APP]})
    card = card_of(rpc.events_until_complete())
    assert card["kind"] == "mac_app.use"
    assert mac.asks_nothing_for(0.05)
    decide(rpc, card, "approve")
    read_state(mac, first)


def read_state(mac: FakeMac, result: Json) -> None:
    read = mac.next_ask()
    assert read["method"] == "apps.state"
    assert {k: v for k, v in read["params"].items() if v is not None} == PARAMS
    mac.answer(read, result)


def click_card(mac: FakeMac, rpc: Rpc, label: str, snapshot: str) -> Json:
    card = card_of(rpc.events_until_complete())
    assert card["kind"] == "auto_review.action"
    assert card["body"]["resumes_voice_click"] is True
    with closing(connect()) as db:
        row = db.execute("SELECT payload FROM approvals WHERE id=?", (card["id"],)).fetchone()
    payload = json.loads(row[0])
    assert payload["context"]["target"]["title"] == label
    assert payload["device_id"] == "here" and payload["arguments"]["snapshot"] == snapshot
    assert mac.asks_nothing_for(0.06)
    return card


def approve_one(
    mac: FakeMac, rpc: Rpc, label: str, snapshot: str, element: int, after: Json
) -> str:
    card = click_card(mac, rpc, label, snapshot)
    decide(rpc, card, "approve")
    click = mac.next_ask()
    assert click["method"] == "apps.click"
    assert {k: v for k, v in click["params"].items() if v is not None} == {
        **PARAMS,
        "element": element,
        "snapshot": snapshot,
        "tell_unconfirmed": True,
    }
    mac.answer(click, {"via": "ax_press"})
    read_state(mac, after)
    return str(card["id"])


@pytest.mark.parametrize(("first", "second"), [(0, 1), (0, 0), (1, 1), (1, 0)])
def test_only_needed_clicks_get_distinct_reviews(
    client: TestClient, rpc: Rpc, first: int, second: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", raising=False)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", first, second))
        ids: list[str] = []
        if not first:
            ids.append(approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, second)))
        if second:
            ids.append(
                approve_one(
                    mac, rpc, "Music", "start" if first else "middle", 8, screen("end", 1, 0)
                )
            )
        assert len(set(ids)) == 1 - first + second
        result = rpc.events_until_complete()[-1]["payload"]
        assert result["text"] == DONE and not result["to_type"]
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize(
    "bad", ["missing", "ambiguous", "disabled", "mixed", "same_element", "sensitive"]
)
def test_check_both_targets_before_the_first_click(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, bad: str
) -> None:
    fake_openai.fallback_reply("[to read]\nMODEL", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        data = screen("start", 0, 1)
        elements = data["elements"]
        if bad == "missing":
            elements.pop()
        elif bad == "ambiguous":
            elements.append({**OTHER, "id": 20})
        elif bad == "disabled":
            elements[1]["enabled"] = False
        elif bad == "mixed":
            elements[1]["value"] = 2
        elif bad == "same_element":
            elements[0]["description"] = "Music"
            elements.pop()
        else:
            elements[1]["description"] = "Allow access"
        grant_pair(mac, rpc, data)
        result = rpc.events_until_complete()[-1]["payload"]
        assert result["text"] == "MODEL" and not result["to_type"]
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize(
    "bad",
    ["stale", "other_changed", "focus", "moved", "renamed", "lost", "duplicate"],
)
def test_invalid_readback_ends_the_plan(client: TestClient, rpc: Rpc, bad: str) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        data = screen("middle", 1, 1)
        if bad == "stale":
            data["snapshot"] = "start"
        elif bad == "other_changed":
            data["elements"][1]["value"] = 0
        elif bad == "focus":
            data["app"] = {**APP, "active": False}
        elif bad == "moved":
            data["elements"][1]["frame"] = {**OTHER["frame"], "y": 111}
        elif bad == "renamed":
            data["elements"][1]["title"] = "Sound"
        elif bad == "lost":
            data["elements"].pop()
        else:
            data["elements"].append({**ITEM, "id": 10})
        approve_one(mac, rpc, "Dark theme", "start", 6, data)
        result = rpc.events_until_complete()[-1]["payload"]
        assert "verify" in result["text"] and result["text"] != DONE
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize("stop_at", [1, 2])
def test_dismiss_ends_the_request(client: TestClient, rpc: Rpc, stop_at: int) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        if stop_at == 2:
            approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, 1))
            held = click_card(mac, rpc, "Music", "middle")
        else:
            held = click_card(mac, rpc, "Dark theme", "start")
        decide(rpc, held, "dismiss")
        assert mac.asks_nothing_for(0.2)


def test_verify_first_again_before_reporting_both(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, 1))
        approve_one(mac, rpc, "Music", "middle", 8, screen("end", 0, 0))
        assert "verify" in rpc.events_until_complete()[-1]["payload"]["text"]
        assert mac.asks_nothing_for(0.1)


def test_new_snapshot_renumbers_elements(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        data = screen("middle", 1, 1)
        data["elements"][1]["id"] = 80
        approve_one(mac, rpc, "Dark theme", "start", 6, data)
        approve_one(mac, rpc, "Music", "middle", 80, screen("end", 1, 0))
        assert rpc.events_until_complete()[-1]["payload"]["text"] == DONE
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("shows", [3, None])
def test_a_slow_first_change_is_read_again_before_the_second_click(
    client: TestClient, rpc: Rpc, shows: int | None
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        approve_one(mac, rpc, "Dark theme", "start", 6, screen("slow-1", 0, 1))
        for reading in range(2, (shows or 4) + 1):
            read_state(mac, screen(f"slow-{reading}", int(reading == shows), 1))
        if shows:
            approve_one(mac, rpc, "Music", "slow-3", 8, screen("late", 1, 1))
            read_state(mac, screen("end", 1, 0))
        text = rpc.events_until_complete()[-1]["payload"]["text"]
        assert text == (
            DONE
            if shows
            else "I clicked Dark theme, but it still looks unchecked. Check it before trying again."
        )
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize(
    ("instruction", "said"),
    [
        (WORDS, "MODEL"),
        (
            "Check Dark theme checkbox and check Music checkbox.",
            "I couldn’t verify both instructions. I left the controls alone.",
        ),
    ],
)
def test_two_targets_without_window_never_guess(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, instruction: str, said: str
) -> None:
    fake_openai.fallback_reply("[to read]\nMODEL", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        req = {k: v for k, v in PRESS.items() if k != "front_window"}
        rpc.call("compose.submit", {**req, "instruction": instruction})
        result = rpc.events_until_complete()[-1]["payload"]
        assert result["text"] == said
        assert not result["to_type"] and mac.asks_nothing_for(0.05)


def test_interrupt_the_second_click_does_not_issue_or_undo(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        grant_pair(mac, rpc, screen("start", 0, 1))
        approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, 1))
        held = click_card(mac, rpc, "Music", "middle")
        assert (
            rpc.call("session.interrupt", {"session_id": held["session_id"]})["status"]
            == "interrupted"
        )
        recent = rpc.call("approval.list", {"include_recent": True})["cards"]
        assert [c["status"] for c in recent if c["id"] == held["id"]] == ["dismissed"]
        assert mac.asks_nothing_for(0.2)
