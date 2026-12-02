"""Work that needs the rep is claimed once across Devices and acknowledged durably; a finished run
never notifies."""

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def stalls(fake_openai: FakeOpenAI) -> None:
    """The next run repeats one search until it pauses, stuck (Hermes's limits: refused after the
    5th unchanged result, paused on the 7th call)."""
    for n in range(7):
        fake_openai.reply(
            ToolCall("SearchPastChats", {"query": "unfindable-acme"}, call_id=f"search-{n}")
        )


def _stalled_chat(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    stalls(fake_openai)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Find the old Acme conversation")
    return session


def test_a_stuck_chat_is_told_once_and_only_one_device_claims_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = _stalled_chat(fake_openai, rpc)
    first = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert [(n["session_id"], n["kind"]) for n in first] == [(session, "stuck")]
    assert first[0]["heading"] == rpc.call("task.list")["tasks"][0]["instruction"]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    assert rpc.call("notification.ack", {"device_id": "mac", "ids": [first[0]["id"]]})["accepted"]
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_a_finished_run_never_notifies(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Finished the report.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Create a report")
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_a_stuck_chat_being_viewed_is_not_told_without_reexecuting_work(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = _stalled_chat(fake_openai, rpc)
    viewed = rpc.call("notification.claim", {"device_id": "mac", "viewing_session_id": session})
    assert viewed["notifications"] == []
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    assert len(fake_openai.requests) == 7
