"""The engine starts, reads, follows up and cancels a coding job on the cloud computer through the
service's coding routes, held to the wire the service publishes (`tests/conftest.py` fails a test
whose exchange the service would refuse or never answer)."""

import pytest

from atlas.integrations.cloud_computer import Asker
from atlas.integrations.cloud_computer_coding import CodingChanges, ModelRelay
from tests.fakes.fake_cloud_computer import FakeCloudComputer

pytestmark = pytest.mark.anyio

CHAT = Asker(session_id="chat-1", trigger="chat", task_id="task-1", folder="chats/Site")
RELAY = ModelRelay("https://atlas.example.com/model-relay/dana/v1", "job-token-" * 3)


@pytest.fixture
def fake_cloud_computer() -> FakeCloudComputer:
    return FakeCloudComputer()


async def test_a_started_job_comes_back_with_its_branch_and_commits(
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    jobs = fake_cloud_computer.client().coding_jobs

    started = await jobs.start(
        "job-1",
        directory="site",
        prompt="Fix the login bug",
        relay=RELAY,
        asker=CHAT,
        brief="Commit to atlas/job-1.",
        work_branch="atlas/job-1",
    )
    fake_cloud_computer.finish_coding_job(
        "job-1",
        branch="atlas/job-1",
        commits=[("a" * 40, "Fix the login bug")],
        summary="Fixed.",
        changes={"added": 12, "removed": 3, "files": 2},
    )
    ended = await jobs.status("job-1", CHAT)

    assert started.state == "starting"
    assert (ended.state, ended.branch, ended.commits, ended.summary) == (
        "done",
        "atlas/job-1",
        (("a" * 40, "Fix the login bug"),),
        "Fixed.",
    )
    assert ended.changes == CodingChanges(added=12, removed=3, files=2)
    sent = fake_cloud_computer.requests[-2].body
    assert sent["model_relay"] == {
        "base_url": "https://atlas.example.com/model-relay/dana/v1",
        "token": "job-token-" * 3,
    }
    assert sent["folder"] == "chats/Site"


async def test_a_follow_up_and_a_cancel_reach_the_job(
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    jobs = fake_cloud_computer.client().coding_jobs
    await jobs.start("job-2", directory="site", prompt="Add a footer", relay=RELAY, asker=CHAT)

    await jobs.reply("job-2", "Make it blue", CHAT, mode="steer")
    cancelled = await jobs.cancel("job-2", CHAT)
    transcript = await jobs.transcript("job-2", CHAT)

    assert fake_cloud_computer.coding_replies == [("job-2", "Make it blue")]
    [sent] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert sent["mode"] == "steer"
    assert cancelled.state == "stopped"
    assert [entry["text"] for entry in transcript["entries"]] == ["Add a footer"]
