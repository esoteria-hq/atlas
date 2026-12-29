"""Retirement of old migration instances in `infra/server/machine_data.py`."""

import json
import time
from pathlib import Path
from typing import Any

import machine_data
import pytest

from atlas.machines.aws import TAG


class _FakeEc2:
    def __init__(self, profile: str, on_terminate: Any) -> None:
        self._profile = profile
        self._on_terminate = on_terminate
        self.terminated: list[str] = []

    def describe_instances(self, *, InstanceIds: list[str]) -> dict[str, Any]:
        return {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": InstanceIds[0],
                            "State": {"Name": "stopped"},
                            "Tags": [{"Key": TAG, "Value": self._profile}],
                        }
                    ]
                }
            ]
        }

    def terminate_instances(self, *, InstanceIds: list[str]) -> None:
        self.terminated.extend(InstanceIds)
        self._on_terminate()


def test_retire_never_moves_unterminated_instance_when_clock_advances_mid_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(machine_data, "STATE", tmp_path)
    clock = [1002.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])

    def advance_clock() -> None:
        clock[0] = 1010.0

    ec2 = _FakeEc2("alice", on_terminate=advance_clock)
    state: dict[str, Any] = {
        "phase": "ready",
        "ready_at": 900.0,
        "candidate": {"machine_id": "i-candidate"},
        "last_backup": {"machine_id": "i-candidate", "completed_at": 950.0},
        "retired": [
            {"machine_id": "i-later", "after": 1005.0},
            {"machine_id": "i-due", "after": 1000.0},
        ],
    }

    machine_data.retire(ec2, "alice", state)

    assert ec2.terminated == ["i-due"]
    assert [item["machine_id"] for item in state["cleanup_pending"]] == ["i-due"]
    assert [item["machine_id"] for item in state["retired"]] == ["i-later"]
    saved = json.loads((tmp_path / "alice.json").read_text())
    assert [item["machine_id"] for item in saved["cleanup_pending"]] == ["i-due"]
    assert [item["machine_id"] for item in saved["retired"]] == ["i-later"]


def test_retire_uses_single_timestamp_snapshot_so_no_item_vanishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(machine_data, "STATE", tmp_path)
    ticks = iter([1002.0, 1002.0, 1002.0, 1010.0])
    monkeypatch.setattr(time, "time", lambda: next(ticks, 1010.0))

    ec2 = _FakeEc2("alice", on_terminate=lambda: None)
    state: dict[str, Any] = {
        "phase": "ready",
        "ready_at": 900.0,
        "candidate": {"machine_id": "i-candidate"},
        "last_backup": {"machine_id": "i-candidate", "completed_at": 950.0},
        "retired": [{"machine_id": "i-borderline", "after": 1005.0}],
    }

    machine_data.retire(ec2, "alice", state)

    assert ec2.terminated == []
    assert state["cleanup_pending"] == []
    assert [item["machine_id"] for item in state["retired"]] == ["i-borderline"]
