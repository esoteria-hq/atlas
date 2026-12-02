"""Projects are dropped: the user sets up a routine without one, and no method or tool takes one
(docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md)."""

import pytest

from tests.api.rpc import Rpc, RpcError

SCHEDULE = {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"}


def test_a_routine_is_set_up_without_a_project(rpc: Rpc) -> None:
    routine = rpc.call(
        "routine.save", {"name": "Reports", "instruction": "Write the report", "trigger": SCHEDULE}
    )["routine"]

    assert "project_ids" not in routine
    with pytest.raises(RpcError, match="-32602"):
        rpc.call(
            "routine.save",
            {
                "name": "Reports",
                "instruction": "Write the report",
                "trigger": SCHEDULE,
                "project_ids": ["a" * 32],
            },
        )


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("project.create", {"name": "Launch"}),
        ("project.list", {}),
        ("project.delete", {"project_id": "a" * 32}),
    ],
)
def test_no_project_method_is_left(rpc: Rpc, method: str, params: dict[str, object]) -> None:
    with pytest.raises(RpcError, match="-32601"):
        rpc.call(method, params)
