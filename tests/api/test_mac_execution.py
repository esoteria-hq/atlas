"""Each computer's Execution setting, Grok Bot's "Execution on this computer": Ask every time until
the user changes it, then Always allow or Never allow (.scratch/mac-run-and-change/issues/01)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError


def test_a_computer_with_commands_on_asks_every_time_until_the_user_changes_it(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_commands"):
        before = rpc.call("mac_execution.list")["computers"]
        changed = rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        after = rpc.call("mac_execution.list")["computers"]

    assert before == [{"device_id": "mac-1", "name": "Vivek's MacBook Pro", "mode": "ask"}]
    assert changed == {"device_id": "mac-1", "name": "Vivek's MacBook Pro", "mode": "always"}
    assert after == [changed]


def test_a_computer_atlas_has_never_seen_is_refused(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_commands"), pytest.raises(RpcError):
        rpc.call("mac_execution.set", {"device_id": "elsewhere", "mode": "never"})
