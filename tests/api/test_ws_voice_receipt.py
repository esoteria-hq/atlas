"""A click with a missing receipt must never be mistaken for a refusal or retried."""

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_approvals import decide
from tests.api.test_ws_checkbox_pair import approve_one, click_card, grant_pair, screen
from tests.api.test_ws_named_controls import BEFORE, state
from tests.waits import until


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


@pytest.mark.parametrize("step", ["single", "first", "second"])
def test_no_receipt_after_a_click_warns_without_retry(
    client: TestClient, rpc: Rpc, step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        if step == "single":
            state(mac, rpc, BEFORE)
            card = click_card(mac, rpc, "Dark theme", "before")
        else:
            grant_pair(mac, rpc, screen("start", 0, 1))
            if step == "second":
                approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, 1))
                card = click_card(mac, rpc, "Music", "middle")
            else:
                card = click_card(mac, rpc, "Dark theme", "start")
        decide(rpc, card, "approve")
        sent = mac.next_ask()
        assert sent["method"] == "apps.click"
        assert sent["params"]["element"] == (8 if step == "second" else 6)
        # Close the line after receiving the command, with no reply about what happened.
    with mac_on_the_line(client, "mac_apps", device_id="here") as replacement:

        def missing_receipt() -> bool:
            cards = rpc.call("approval.list", {"include_recent": True})["cards"]
            return any(c["id"] == card["id"] and c["status"] == "unknown" for c in cards)

        until(missing_receipt)
        # Wait for evidence about the original click. Never send another to the new line.
        tasks = rpc.call("task.list", {"session_id": card["session_id"]})["tasks"]
        [root] = [t for t in tasks if not t["parent_id"]]
        assert (root["status"], root["wait_reason"]) == ("waiting", "reconciliation")
        assert not root.get("pending_approval_ids")
        assert not rpc.call("mac_app_grants.list")["apps"]
        assert replacement.asks_nothing_for(0.12)
