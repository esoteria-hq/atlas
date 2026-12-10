"""End-to-end WebSocket RPC tests for Settings › Safety & spend (`safety.*`)."""

import uuid

import pytest

from atlas import config
from tests.api.rpc import Rpc, RpcError


def test_safety_read_stop_and_resume_over_rpc(rpc: Rpc) -> None:
    initial = rpc.call("safety.read")
    assert initial["active"] is False
    assert initial["reason"] == ""
    assert initial["hourly_spent_usd"] == 0.0
    assert initial["daily_spent_usd"] == 0.0

    stopped = rpc.call(
        "safety.emergency_stop",
        {"request_key": uuid.uuid4().hex, "reason": "Checking runaway loop"},
    )
    assert stopped["active"] is True
    assert stopped["reason"] == "Checking runaway loop"
    assert stopped["engaged_by"] == "desktop"
    assert stopped["engaged_at"] is not None
    assert stopped["released_at"] is None
    assert stopped["stopped_tasks"] >= 0
    assert stopped["stopped_live_runs"] >= 0

    after_stop = rpc.call("safety.read")
    assert after_stop["active"] is True
    assert after_stop["reason"] == "Checking runaway loop"

    resumed = rpc.call("safety.emergency_resume", {"request_key": uuid.uuid4().hex})
    assert resumed["active"] is False
    assert resumed["released_at"] is not None

    after_resume = rpc.call("safety.read")
    assert after_resume["active"] is False


def test_safety_set_spend_caps_persists_in_config_and_clears_cleanly(rpc: Rpc) -> None:
    config.save_value("execution", {"queued_tasks": 12})

    saved = rpc.call(
        "safety.set_spend_caps",
        {
            "request_key": uuid.uuid4().hex,
            "hourly_cap_usd": 2.5,
            "daily_cap_usd": 15.0,
        },
    )
    assert saved["hourly_cap_usd"] == 2.5
    assert saved["daily_cap_usd"] == 15.0

    policy = config.execution_policy()
    assert policy.hourly_spend_cap_usd == 2.5
    assert policy.daily_spend_cap_usd == 15.0
    assert policy.queued_tasks == 12

    cleared = rpc.call(
        "safety.set_spend_caps",
        {
            "request_key": uuid.uuid4().hex,
            "hourly_cap_usd": None,
            "daily_cap_usd": 20.0,
        },
    )
    assert cleared["hourly_cap_usd"] is None
    assert cleared["daily_cap_usd"] == 20.0
    assert config.execution_policy().hourly_spend_cap_usd is None
    assert config.execution_policy().daily_spend_cap_usd == 20.0


def test_safety_set_spend_caps_rejects_non_positive_values(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call(
            "safety.set_spend_caps",
            {"request_key": uuid.uuid4().hex, "hourly_cap_usd": 0.0, "daily_cap_usd": 10.0},
        )
    with pytest.raises(RpcError):
        rpc.call(
            "safety.set_spend_caps",
            {"request_key": uuid.uuid4().hex, "hourly_cap_usd": -1.0, "daily_cap_usd": 10.0},
        )
