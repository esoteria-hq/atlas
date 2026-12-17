"""Settings › Search over /ws: every provider with what it does, the user's pick and the one
searches go to now; a pasted key Tested with its provider before the key file keeps it, Tested
again, and removed. No answer holds a key."""

import json

import httpx
import pytest

from atlas import paths
from atlas.integrations import search_providers
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc, RpcError

KEY = "exa-users-own-key-0123456789"


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


class Exa:
    """Exa as its Test reaches it: a one-result search, answered or refused."""

    def __init__(self) -> None:
        self.refusing = False
        self.asked: list[httpx.Request] = []

    def serve(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.refusing:
            return httpx.Response(401, json={"error": "Invalid API key", "tag": "x"})
        return httpx.Response(200, json={"requestId": "r", "results": []})


@pytest.fixture
def exa(monkeypatch: pytest.MonkeyPatch) -> Exa:
    served = Exa()
    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(served.serve))
    return served


def _key_file() -> str:
    return paths.key_file().read_text() if paths.key_file().is_file() else ""


def test_settings_lists_every_provider_and_searches_the_free_way_before_any_pick(
    rpc: Rpc,
) -> None:
    search = rpc.call("web_search.get", {})

    assert [(p["id"], p["does"]) for p in search["providers"]] == [
        ("free", ["search", "pages"]),
        ("tavily", ["search", "pages"]),
        ("perplexity", ["search"]),
        ("exa", ["search", "pages"]),
        ("brave", ["search"]),
        ("firecrawl", ["search", "pages"]),
    ]
    assert (search["picked"], search["in_use"], search["browser"]) == (None, "free", True)


def test_a_key_the_provider_takes_is_kept_and_picked_and_never_said_back(
    rpc: Rpc, exa: Exa
) -> None:
    checked = rpc.call("web_search.save_key", {"provider": "exa", "key": f"  {KEY}\n"})

    assert checked["works"]
    assert checked["said"].startswith("Exa answered in ")
    assert (checked["search"]["picked"], checked["search"]["in_use"]) == ("exa", "exa")
    [shown] = [p for p in checked["search"]["providers"] if p["id"] == "exa"]
    assert shown["key_from"] == "key_file"
    assert f"EXA_API_KEY={KEY}\n" in _key_file()
    assert exa.asked[0].headers["x-api-key"] == KEY
    assert KEY not in json.dumps(checked)


def test_a_key_the_provider_refuses_is_said_and_nothing_is_kept(rpc: Rpc, exa: Exa) -> None:
    exa.refusing = True

    checked = rpc.call("web_search.save_key", {"provider": "exa", "key": KEY})

    assert not checked["works"]
    assert checked["said"] == (
        "Exa refused this key. Copy it again from https://dashboard.exa.ai/api-keys."
    )
    assert "EXA_API_KEY" not in _key_file()
    assert checked["search"]["in_use"] == "free"


def test_a_key_that_isnt_the_providers_shape_is_refused_unsent(rpc: Rpc, exa: Exa) -> None:
    checked = rpc.call("web_search.save_key", {"provider": "tavily", "key": KEY})

    assert checked["said"] == "That isn't a Tavily key: theirs start with tvly-."
    assert exa.asked == []


def test_test_asks_the_provider_again_and_remove_goes_back_to_the_free_search(
    rpc: Rpc, exa: Exa
) -> None:
    rpc.call("web_search.save_key", {"provider": "exa", "key": KEY})
    exa.refusing = True

    tested = rpc.call("web_search.test_key", {"provider": "exa"})
    removed = rpc.call("web_search.remove_key", {"provider": "exa"})

    assert not tested["works"]
    assert "Exa refused this key" in tested["said"]
    assert removed["in_use"] == "free"
    assert "EXA_API_KEY" not in _key_file()


def test_a_provider_with_no_key_cant_be_picked_but_the_free_one_can(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="Add your Brave Search key first."):
        rpc.call("web_search.choose", {"provider": "brave"})

    search = rpc.call("web_search.choose", {"provider": "free"})

    assert (search["picked"], search["in_use"]) == ("free", "free")


def test_hosted_atlas_refuses_web_search_changes(rpc: Rpc, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas.config_profile.self_hosted", lambda: False)

    with pytest.raises(RpcError, match="self-hosted Atlas"):
        rpc.call("web_search.choose", {"provider": "free"})
    with pytest.raises(RpcError, match="self-hosted Atlas"):
        rpc.call("web_search.save_key", {"provider": "exa", "key": KEY})
    with pytest.raises(RpcError, match="self-hosted Atlas"):
        rpc.call("web_search.remove_key", {"provider": "exa"})


def test_settings_shows_connected_subscription_in_use_and_switches_to_free_and_back(
    rpc: Rpc, exa: Exa
) -> None:
    from atlas.store import model_keys
    from atlas.store import subscription_waterfall as waterfall_store
    from atlas.store.db import connect

    with connect() as db:
        model_keys.choose_subscription(db, "claude", now=1_700_000_000.0)
        waterfall_store.save_backup(
            db, waterfall_store.SubscriptionSpec("chatgpt"), now=1_700_000_000.0
        )

    initial = rpc.call("web_search.get", {})
    assert initial["subscription"] == {
        "name": "claude",
        "label": "Claude subscription",
        "backup": "chatgpt",
        "limited": False,
    }
    assert (initial["picked"], initial["in_use"]) == (None, "subscription")

    on_free = rpc.call("web_search.choose", {"provider": "free"})
    assert (on_free["picked"], on_free["in_use"]) == ("free", "free")

    back_to_sub = rpc.call("web_search.choose", {"provider": "subscription"})
    assert (back_to_sub["picked"], back_to_sub["in_use"]) == ("subscription", "subscription")

    saved = rpc.call("web_search.save_key", {"provider": "exa", "key": KEY})
    assert saved["works"] and saved["search"]["in_use"] == "exa"

    removed = rpc.call("web_search.remove_key", {"provider": "exa"})
    assert removed["in_use"] == "subscription"


def test_choosing_subscription_without_one_connected_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError, match="Connect a Claude or ChatGPT subscription"):
        rpc.call("web_search.choose", {"provider": "subscription"})


def test_subscription_search_marks_limited_and_falls_back_during_cooldown(rpc: Rpc) -> None:
    from atlas.store import model_keys
    from atlas.store import subscription_waterfall as waterfall_store
    from atlas.store.db import connect

    with connect() as db:
        model_keys.choose_subscription(db, "chatgpt", now=1_700_000_000.0)
        waterfall_store.record_cooldown(
            db, "chatgpt", now=1_700_000_000.0, resets_at=9_999_999_999.0, reason="rate_limit"
        )

    shown = rpc.call("web_search.get", {})
    assert shown["subscription"] == {
        "name": "chatgpt",
        "label": "ChatGPT subscription",
        "backup": None,
        "limited": True,
    }
    assert shown["in_use"] == "free"
