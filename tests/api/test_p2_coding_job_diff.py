"""P2-2: Coding job unified diff and per-step command/tool output."""

from __future__ import annotations

import pytest

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_cards import (
    _launched,  # pyright: ignore[reportPrivateUsage] - test reuses launch helper
    _until_state,  # pyright: ignore[reportPrivateUsage] - test reuses state wait helper
)
from tests.api.test_ws_coding_jobs import RELAY
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def test_coding_job_work_returns_sanitized_diff_and_step_output(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id, _ = _launched(fake_openai, rpc)
    _until_state(rpc, session, "working")
    raw_output = f"FAILED /data/home/coding-jobs/{job_id}/tests/test_login.py::test_redirect"
    raw_diff = (
        f"diff --git a/src/login.py b/src/login.py\n"
        f"@@ -1,2 +1,2 @@\n"
        f"-return '/login'\n"
        f"+return '/home'  # /data/home/coding-jobs/{job_id}/src/login.py\n"
    )
    fake_cloud_computer.said_in_coding_job(
        job_id,
        "Ran the login suite.",
        tools=[
            {
                "tool": "bash",
                "status": "error",
                "title": "pytest tests/test_login.py",
                "output": raw_output,
            }
        ],
        diff=raw_diff,
    )

    work = rpc.call("coding_job.work", {"job_id": job_id})

    step = work["entries"][-1]["steps"][0]
    assert step["output"] == "FAILED tests/test_login.py::test_redirect"
    assert "/data/home/coding-jobs/" not in (step["output"] or "")
    assert work["diff"] is not None
    assert "+return '/home'  # src/login.py" in work["diff"]
    assert "/data/home/coding-jobs/" not in work["diff"]
