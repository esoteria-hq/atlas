"""An app of the apps table switched off, built but not offered until its vendor permits apps like
Atlas: missing from the Connectors page, refused by Connect and by a key in plain words, and never
reached, not even through a connection the rep made before it was switched off."""

from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from atlas.apps import App
from tests.api import app_sign_ins
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_rest_vendor import FakeRestVendor
from tests.fakes.mcp_vendors import serve_hunter_tools

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")

# Why the fake entry is switched off, as an entry of the twelve says it.
WHY = "Hunter's terms don't allow outside apps (Esoteria's terms review, 2026-10-11)."
REFUSED = "Atlas can't connect Hunter until Hunter allows apps like Atlas to use it."


def hunter() -> App:
    entry = apps.app_named("hunter")
    assert entry is not None
    return entry


@pytest.fixture
def hunter_switched_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apps, "APPS", (replace(hunter(), switched_off=WHY),))


def test_an_app_switched_off_is_missing_from_the_connectors_page(
    rpc: Rpc, hunter_switched_off: None
) -> None:
    connectors = rpc.call("connector.list")["connectors"]

    assert [c["id"] for c in connectors if c["shelf"] == "find_people"] == ["apollo"]
    assert "hunter" not in rpc.call("connection.list")["providers"]


def test_connect_on_an_app_switched_off_is_refused_in_words_before_anything_reaches_the_app(
    rpc: Rpc, fake_hunter: FakeMcpVendor, hunter_switched_off: None
) -> None:
    with pytest.raises(RpcError) as refused:
        app_sign_ins.start(rpc, "hunter")

    assert refused.value.message == REFUSED
    assert fake_hunter.requests == []
    assert rpc.call("connection.list")["sign_in_problem"] is None


def test_a_key_for_an_app_switched_off_is_refused_in_words_with_nothing_sent_or_kept(
    rpc: Rpc, fake_api_apps: dict[str, FakeRestVendor], monkeypatch: pytest.MonkeyPatch
) -> None:
    coresignal = apps.app_named("coresignal")
    assert coresignal is not None
    why = "Coresignal's terms don't allow outside apps (a review that hasn't happened)."
    monkeypatch.setattr(apps, "APPS", (replace(coresignal, switched_off=why),))
    fake_api_apps["coresignal"].give_key("cs-key-0123", PRIYA)

    added = rpc.call(
        "connection.add_key", {"connector": "coresignal", "key": "cs-key-0123", "settings": {}}
    )

    assert added == {
        "connection": None,
        "refused": "Atlas can't connect Coresignal until Coresignal allows apps like Atlas to use"
        " it.",
        "guesses": {},
        "setup": None,
    }
    assert fake_api_apps["coresignal"].requests == []
    assert rpc.call("connection.list")["connections"] == []


def test_a_connection_made_before_its_app_was_switched_off_is_never_reached(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, PRIYA)
    fake_hunter.requests.clear()
    monkeypatch.setattr(apps, "APPS", (replace(hunter(), switched_off=WHY),))

    searched, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": "my leads lists"})
    named, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"query": "leads lists", "app": "hunter"}
    )
    called, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "hunter", "action": "List-Leads-Lists"}
    )

    assert searched["actions"] == []
    assert "could_connect" not in searched
    assert named["error"].startswith("No app is called hunter.")
    assert called["error"].startswith("No app is called hunter.")
    assert fake_hunter.requests == []
