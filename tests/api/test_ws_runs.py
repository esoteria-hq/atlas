"""Every run leaves a row of its own over /ws: its id, what started it and how it ended."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api.app import create_app
from atlas.harness.prompt_fingerprint import fingerprint
from atlas.store import run_marks, runs, traces
from atlas.store.db import connect
from atlas.store.usage import Usage as StoredUsage
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, Usage, prompt_sent

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


@pytest.fixture
def rpc(fake_openai: FakeOpenAI) -> Iterator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=lambda: NOW)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def _runs() -> list[runs.Run]:
    with closing(connect()) as database:
        return runs.recent(database)


def test_a_chat_run_that_answers_leaves_one_run_saying_so(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.", usage=Usage(input_tokens=1_000, output_tokens=50))
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")

    [run] = _runs()
    assert (run.session_id, run.trigger, run.toolset, run.surface) == (
        session_id,
        "chat",
        "chat",
        "chat",
    )
    assert (run.model, run.prompt_version) == ("gpt-6-luna", fingerprint())
    assert (run.started_at, run.ended_at) == (NOW.timestamp(), NOW.timestamp())
    assert (run.ending, run.detail) == ("answered", None)
    # 1,000 × $0.10/M + 50 × $0.50/M = $0.000125
    assert run.usage == StoredUsage(input_tokens=1_000, output_tokens=50, cost_usd=0.000125)
    assert run.task_id is not None


def test_a_run_waiting_on_the_users_answer_ends_waiting_for_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ask("Which year?", ["2026", "2027"]))
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Analyze the renewal")

    [run] = _runs()
    assert (run.ending, run.detail) == ("waiting", "answer")


def test_a_stopped_run_ends_stopped(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    hold.wait_reached()

    rpc.call("session.interrupt", {"session_id": session_id})
    rpc.events_until_complete()

    [run] = _runs()
    assert run.ending == "stopped"


def test_a_run_whose_model_call_fails_ends_failed_saying_why(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.fail(400, "invalid_request_error", "The request was malformed.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")

    [run] = _runs()
    assert run.ending == "failed"
    assert run.detail == (
        "Atlas's model couldn't take this request. That's on our side, not something you did."
    )


def test_each_run_of_a_session_has_its_own_id_newest_first(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("March.")
    fake_openai.reply("April.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")
    rpc.submit(session_id, "And Globex?")

    second, first = _runs()
    assert first.id != second.id
    assert (first.ending, second.ending) == ("answered", "answered")


def test_a_subagents_run_names_the_run_that_assigned_it(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    child = Hold()
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Analyze renewal terms",
            },
        )
    )
    fake_openai.reply("Handed off.")
    fake_openai.reply(
        child, "Renewal is annual.", when=lambda body: "Your assignment:" in prompt_sent(body)
    )
    fake_openai.reply("The child found an annual renewal.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Delegate renewal analysis and report its findings")
    child.wait_reached()
    child.release()
    rpc.events_until_complete()

    recorded = _runs()
    [assigned] = [run for run in recorded if run.session_id == session_id][-1:]
    [subagents] = [run for run in recorded if run.toolset == "child"]
    assert (subagents.parent_run_id, subagents.surface) == (assigned.id, None)
    assert subagents.ending == "answered"
    assert assigned.parent_run_id is None


def _marks(run: runs.Run) -> dict[str, float]:
    with closing(connect()) as database:
        return run_marks.marks_of(database, run.id)


def _failing() -> list[str]:
    with closing(connect()) as database:
        return [run.id for run in run_marks.failing(database)]


def test_the_users_thumbs_on_a_reply_mark_the_run_that_answered(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Acme renews in March.", "end_turn": True})
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "When does Acme renew?")
    [run] = _runs()
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    [message_id] = [message["id"] for message in history if message["role"] == "rep"]

    rpc.call("reply.rate", {"session_id": session_id, "message_id": message_id, "rating": "down"})
    assert _marks(run) == {"thumbs": 0} and _failing() == [run.id]

    rpc.call("reply.rate", {"session_id": session_id, "message_id": message_id, "rating": "up"})
    assert _marks(run) == {"thumbs": 1} and _failing() == []

    rpc.call("reply.rate", {"session_id": session_id, "message_id": message_id, "rating": None})
    assert _marks(run) == {}


def test_a_run_whose_tool_failed_is_flagged_and_counted_failing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("crm_lookup", {"company": "Acme"}, call_id="call-1"))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "I couldn't look that up.", "end_turn": True})
    )
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Look Acme up in the CRM")

    [run] = _runs()
    assert run.ending == "answered"
    assert _marks(run) == {"tool_failure": 1}
    assert _failing() == [run.id]


def test_a_reply_openai_stopped_at_its_length_is_flagged(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Acme renews in", incomplete="max_output_tokens")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "When does Acme renew?")

    [run] = _runs()
    assert _marks(run).get("length") == 1
    with closing(connect()) as database:
        [stopped] = [
            call
            for call in traces.calls(database, run.id)
            if call.error_code == "incomplete:max_output_tokens"
        ]
    assert (stopped.status, stopped.output.text) == ("failed", "Acme renews in")
