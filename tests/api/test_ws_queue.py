"""Interactive tasks join a bounded queue and cannot consume another queued request."""

from atlas import paths
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold


def test_chat_capacity_queues_work_until_a_worker_is_available(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    first = Hold()
    fake_openai.reply(first, "First report.")
    fake_openai.reply("Second report.")
    a = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": a, "text": "First request"})
    first.wait_reached()
    b = rpc.call("session.create")["session_id"]
    rpc.submit(b, "Second request")
    listed = rpc.call("task.list")["tasks"]
    assert next(t for t in listed if t["session_id"] == b)["status"] == "ready"
    assert len(fake_openai.requests) == 1
    first.release()
    rpc.events_until_complete()
    rpc.events_until_complete()
    listed = rpc.call("task.list")["tasks"]
    assert all(t["status"] == "completed" for t in listed)
