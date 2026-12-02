"""Purchase permission follows the selected payment method across Ramp and Link."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.test_ws_ramp_purchases import (
    app_options,
    connect_link,
    propose,
    ramp,
    tool_output,
)
from tests.fakes.fake_link import FakeLink
from tests.fakes.fake_openai import FakeOpenAI

__all__ = ["app_options", "ramp"]


@pytest.mark.parametrize("disabled", ["ramp", "link"])
def test_purchase_permission_follows_the_selected_link_card(
    rpc: Rpc, browser: TestClient, fake_link: FakeLink, fake_openai: FakeOpenAI, disabled: str
) -> None:
    connect_link(rpc, browser, fake_link)
    selected = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == disabled
    )
    rpc.call(
        "permission_levels.set",
        {"connection_id": selected, "action": "RequestCardPurchase", "enabled": False},
    )

    _, events = propose(fake_openai, rpc, pay_with="Visa ending 4242")

    output: dict[str, Any] = tool_output(fake_openai)
    if disabled == "link":
        assert "switched" in output["error"]
        assert not fake_link.spend_requests
        assert not any(e["type"] == "approval.request" for e in events)
    else:
        assert "error" not in output
        assert len(fake_link.spend_requests) == 1
