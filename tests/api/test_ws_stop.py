"""Stopping a run: session.interrupt, what the stopped reply keeps, and the run after it."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google
from tests.api.memory_calls import entries_on_disk
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_chat import FAKE_USAGE, NO_USAGE
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import blocked, review
from tests.fakes.side_calls import is_side_call, is_title_call
from tests.waits import until

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


STEP_AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
NOT_RUN = "Not run: you stopped Atlas."


def _stop(rpc: Rpc, session_id: str) -> list[Json]:
    result = rpc.call("session.interrupt", {"session_id": session_id})
    assert result == {"status": "interrupted"}
    return rpc.events_until_complete()


def test_a_stop_mid_reply_ends_the_run_at_once_with_what_atlas_wrote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    hold.wait_reached()
    assert rpc.event()["payload"] == {"text": "Acme renews "}

    events = _stop(rpc, session_id)

    assert [(event["type"], event["payload"]) for event in events] == [
        (
            "message.complete",
            _interrupted("Acme renews "),
        )
    ]


def _interrupted(text: str, *, usage: Json = NO_USAGE, acted: bool = False) -> Json:
    return {
        "status": "interrupted",
        "text": text,
        "error": None,
        "reason": None,
        "held": False,
        "usage": usage,
        "acted": acted,
        "checked_in": False,
        "to_type": None,
        "before_steps": False,
        "call_ids": [],
    }


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def _stopped_mid_reply(fake_openai: FakeOpenAI, rpc: Rpc, *parts: str) -> str:
    hold = Hold()
    fake_openai.reply(*parts, hold, "never sent")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    hold.wait_reached()
    for _ in parts:
        rpc.event()
    _stop(rpc, session_id)
    return session_id


def test_the_stopped_reply_stays_in_the_history_marked_interrupted(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    session_id = _stopped_mid_reply(fake_openai, rpc, "Acme renews ", "in ")

    with client.websocket_connect("/ws") as other:
        history = _history(Rpc(other), session_id)

    asked, reply = history
    assert (asked["text"], asked["interrupted"]) == ("When does Acme renew?", False)
    assert reply["role"] == "atlas"
    assert reply["text"] == "Acme renews in "
    assert reply["parts"] == [{"kind": "text", "text": "Acme renews in "}]
    assert reply["interrupted"] is True


def test_the_next_message_runs_normally_and_the_model_reads_the_stopped_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _stopped_mid_reply(fake_openai, rpc, "Acme renews ", "in ")
    fake_openai.reply("March 3.")

    events = rpc.submit(session_id, "Just the date, please")

    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == "March 3."
    sent = conversation(fake_openai.requests[-1])
    assert [(item["role"], item["content"].split("\n\n[Now:")[0]) for item in sent] == [
        ("user", "When does Acme renew?"),
        ("assistant", "Acme renews in "),
        ("user", "Just the date, please"),
    ]


REMEMBER = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}


def test_a_stop_after_a_tool_round_keeps_its_steps_and_the_next_request_pairs_every_call(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="call-1"))
    fake_openai.reply("Saved. Next, ", hold, "never sent")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Remember I cover the Nordics"})
    hold.wait_reached()
    before = [rpc.event()["type"] for _ in range(3)]

    events = _stop(rpc, session_id)

    assert before == ["tool.start", "tool.complete", "message.delta"]
    assert [(event["type"], event["payload"]) for event in events] == [
        (
            "message.complete",
            _interrupted("Saved. Next, ", usage=FAKE_USAGE, acted=True),
        )
    ]
    reply = _history(rpc, session_id)[-1]
    assert [part["kind"] for part in reply["parts"]] == ["tool", "text"]
    assert reply["parts"][0]["ok"] is True
    assert (reply["text"], reply["interrupted"]) == ("Saved. Next, ", True)

    fake_openai.reply("Done.")
    rpc.submit(session_id, "Thanks")
    sent = conversation(fake_openai.requests[-1])
    assert [item.get("type") for item in sent] == [
        "message",
        "function_call",
        "function_call_output",
        "message",
        "message",
    ]
    assert sent[1]["call_id"] == sent[2]["call_id"] == "call-1"
    assert sent[3] == {"type": "message", "role": "assistant", "content": "Saved. Next, "}


QUOTA = {"action": "write", "section": "Notes", "fact": "Quota is 1.2M."}
CANCELLED = (
    "[Stopped by the user: UpdateMemory did not run. Run nothing else from before the stop unless "
    "the user asks again; when you next reply, say in one line what was done and what was not.]"
)


def test_calls_the_stopped_model_call_had_made_are_kept_with_their_reasoning_and_never_run(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    hold = Hold()
    fake_openai.reply(
        Reasoning("enc-1"),
        "Saving both. ",
        ToolCall("UpdateMemory", REMEMBER, call_id="call-1"),
        Reasoning("enc-2"),
        ToolCall("UpdateMemory", QUOTA, call_id="call-2"),
        hold,
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Remember my region and quota"})
    hold.wait_reached()
    assert rpc.event()["type"] == "message.delta"

    events = _stop(rpc, session_id)

    assert [(event["type"], event["payload"]) for event in events] == [
        (
            "tool.start",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "arguments": REMEMBER,
                "doing": "Remembering “Covers the Nordics.” about you",
                "did": "Remembered “Covers the Nordics.” about you",
                "at": STEP_AT,
            },
        ),
        (
            "tool.complete",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "ok": False,
                "summary": NOT_RUN,
                "at": STEP_AT,
                "info_cards": [],
            },
        ),
        (
            "tool.start",
            {
                "tool_call_id": "call-2",
                "name": "UpdateMemory",
                "arguments": QUOTA,
                "doing": "Remembering “Quota is 1.2M.” about you",
                "did": "Remembered “Quota is 1.2M.” about you",
                "at": STEP_AT,
            },
        ),
        (
            "tool.complete",
            {
                "tool_call_id": "call-2",
                "name": "UpdateMemory",
                "ok": False,
                "summary": NOT_RUN,
                "at": STEP_AT,
                "info_cards": [],
            },
        ),
        (
            "message.complete",
            _interrupted("Saving both. "),
        ),
    ]
    assert entries_on_disk(isolated_home, "USER.md") == []
    reply = _history(rpc, session_id)[-1]
    assert [(part["kind"], part.get("ok")) for part in reply["parts"]] == [
        ("text", None),
        ("tool", False),
        ("tool", False),
    ]
    assert reply["interrupted"] is True

    fake_openai.reply("Which first?")
    rpc.submit(session_id, "Go on")
    sent = conversation(fake_openai.requests[-1])
    assert [_item(item) for item in sent[1:-1]] == [
        ("reasoning", "enc-1"),
        ("reasoning", "enc-2"),
        ("message", "Saving both. "),
        ("function_call", "call-1"),
        ("function_call", "call-2"),
        ("function_call_output", "call-1"),
        ("function_call_output", "call-2"),
    ]
    assert [item["output"] for item in sent if "output" in item] == [
        CANCELLED,
        "[Stopped by the user: UpdateMemory did not run.]",
    ]


def test_calls_cut_short_while_their_reasoning_was_unfinished_are_dropped_and_the_words_kept(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    hold = Hold()
    fake_openai.reply(
        "Saving that. ",
        ToolCall("UpdateMemory", REMEMBER, call_id="call-1"),
        Reasoning("enc-unfinished", hold=hold),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Remember my region"})
    hold.wait_reached()
    assert rpc.event()["type"] == "message.delta"

    events = _stop(rpc, session_id)

    assert [(event["type"], event["payload"]["text"]) for event in events] == [
        ("message.complete", "Saving that. ")
    ]
    assert entries_on_disk(isolated_home, "USER.md") == []
    reply = _history(rpc, session_id)[-1]
    assert (reply["parts"], reply["interrupted"]) == (
        [{"kind": "text", "text": "Saving that. "}],
        True,
    )
    fake_openai.reply("Which first?")
    rpc.submit(session_id, "Go on")
    sent = conversation(fake_openai.requests[-1])
    assert [_item(item) for item in sent[1:-1]] == [("message", "Saving that. ")]


def test_a_stop_that_lands_after_the_call_finished_counts_its_usage_and_runs_none_of_its_calls(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    closing = Hold()
    fake_openai.reply(
        "Saving that. ", ToolCall("UpdateMemory", REMEMBER, call_id="call-1"), closing=closing
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Remember my region"})
    closing.wait_reached()
    assert rpc.event()["type"] == "message.delta"

    events = _stop(rpc, session_id)

    assert [(event["type"], event["payload"]) for event in events] == [
        (
            "tool.start",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "arguments": REMEMBER,
                "doing": "Remembering “Covers the Nordics.” about you",
                "did": "Remembered “Covers the Nordics.” about you",
                "at": STEP_AT,
            },
        ),
        (
            "tool.complete",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "ok": False,
                "summary": NOT_RUN,
                "at": STEP_AT,
                "info_cards": [],
            },
        ),
        (
            "message.complete",
            _interrupted("", usage=FAKE_USAGE),
        ),
    ]
    assert entries_on_disk(isolated_home, "USER.md") == []
    reply = _history(rpc, session_id)[-1]
    assert [(part["kind"], part.get("ok")) for part in reply["parts"]] == [
        ("text", None),
        ("tool", False),
    ]
    assert reply["interrupted"] is True
    fake_openai.reply("Which region?")
    rpc.submit(session_id, "Go on")
    sent = conversation(fake_openai.requests[-1])
    assert [_item(item) for item in sent[1:-1]] == [
        ("message", "Saving that. "),
        ("function_call", "call-1"),
        ("function_call_output", "call-1"),
    ]
    assert sent[3]["output"] == CANCELLED


def _item(sent: Json) -> tuple[str, str]:
    match sent:
        case {"type": "reasoning", "encrypted_content": str() as encrypted}:
            return "reasoning", encrypted
        case {"type": "message", "content": str() as content}:
            return "message", content
        case {"type": str() as kind, "call_id": str() as call_id}:
            return kind, call_id
        case _:
            raise AssertionError(f"unexpected input item {sent}")


def test_a_stop_before_atlas_wrote_anything_still_shows_a_stopped_reply(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(Reasoning("enc-cut"), hold, "never sent")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    hold.wait_reached()

    events = _stop(rpc, session_id)

    assert [event["payload"]["text"] for event in events] == [""]
    assert events[-1]["payload"]["status"] == "interrupted"
    reply = _history(rpc, session_id)[-1]
    assert (reply["role"], reply["text"], reply["parts"], reply["interrupted"]) == (
        "atlas",
        "",
        [],
        True,
    )
    fake_openai.reply("March 3.")
    rpc.submit(session_id, "Go on")
    assert [item["role"] for item in conversation(fake_openai.requests[-1])] == ["user", "user"]


def test_stopping_a_session_with_no_run_going_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = rpc.call("session.create")["session_id"]
    assert rpc.call("session.interrupt", {"session_id": session_id}) == {"status": "not_running"}
    fake_openai.reply("Acme renews in March.")
    rpc.submit(session_id, "When does Acme renew?")
    before = _history(rpc, session_id)

    answer = rpc.call("session.interrupt", {"session_id": session_id})

    assert answer == {"status": "not_running"}
    assert _history(rpc, session_id) == before
    assert before[-1]["interrupted"] is False
    with pytest.raises(RpcError) as refused:
        rpc.call("session.interrupt", {"session_id": "no-such-session"})
    assert refused.value.code == 4004


def test_after_a_restart_a_stored_session_has_no_run_to_stop(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in March.")
    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        rpc.submit(session_id, "When does Acme renew?")

    with _engine(fake_openai, clock) as rpc:
        answer = rpc.call("session.interrupt", {"session_id": session_id})

    assert answer == {"status": "not_running"}


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def test_a_stop_cuts_short_the_run_alone_and_the_session_still_gets_its_title(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    replying, titling = Hold(), Hold()
    fake_openai.reply("Acme renews ", replying, "never sent")
    fake_openai.reply(titling, '{"title": "Acme renewal date"}', when=is_title_call)
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "When does Acme renew?"})
    replying.wait_reached()
    titling.wait_reached()
    assert rpc.event()["type"] == "message.delta"

    _stop(rpc, session_id)
    titling.release()

    assert rpc.event()["payload"] == {"title": "Acme renewal date"}


EMAIL_TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Thursday", "body": "3 works."}


def _draft_held_mid_reply(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> tuple[str, Json]:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    hold = Hold()
    fake_openai.reply(ToolCall("email_send", EMAIL_TO_PRIYA, call_id="draft-1"))
    fake_openai.reply("Drafted for Priya. Also, ", hold, "never sent")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Draft an email to Priya"})
    hold.wait_reached()
    card: Json | None = None
    while True:
        event = rpc.event()
        if event["type"] == "approval.request":
            card = event["payload"]["card"]
        if event["type"] == "message.delta":
            break
    assert card is not None
    return session_id, card


def _listed_card(rpc: Rpc, card_id: str) -> Json:
    [found] = [
        each
        for each in rpc.call("approval.list", {"include_recent": True})["cards"]
        if each["id"] == card_id
    ]
    return found


def test_a_stop_mid_reply_keeps_the_replys_own_pending_card_approvable(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    session_id, card = _draft_held_mid_reply(fake_openai, rpc, browser, fake_google)

    _stop(rpc, session_id)

    kept = _listed_card(rpc, card["id"])
    assert (kept["status"], kept["review_problem"]) == ("pending", None)
    asked = len(fake_openai.requests)
    fake_openai.reply(ToolCall("SendToUser", {"content": "Sent to Priya.", "end_turn": True}))
    decide(rpc, kept, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent("rowan@example.com")) == 1
    rpc.settle_review_turns()
    assert any(
        "The user pressed Send on your email draft card" in str(request["input"])
        for request in fake_openai.requests[asked:]
    )


def test_explicit_task_stop_withdraws_the_replys_card_and_blocks_bring_back(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    session_id, card = _draft_held_mid_reply(fake_openai, rpc, browser, fake_google)
    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]

    _stop(rpc, session_id)
    assert _listed_card(rpc, card["id"])["review_problem"] is None

    assert rpc.call("task.stop", {"task_id": task["id"]}) == {"accepted": True}
    withdrawn = _listed_card(rpc, card["id"])
    assert withdrawn["status"] == "dismissed"
    with pytest.raises(RpcError):
        rpc.call("approval.bring_back", {"approval_id": card["id"]})
    assert fake_google.sent("rowan@example.com") == []


def test_superseded_work_still_blocks_a_card_kept_after_stop(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    from contextlib import closing

    from atlas.store.db import connect

    session_id, card = _draft_held_mid_reply(fake_openai, rpc, browser, fake_google)
    _stop(rpc, session_id)
    assert _listed_card(rpc, card["id"])["review_problem"] is None

    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET superseded=1 WHERE id=?", (task["id"],))
        database.commit()

    blocked = _listed_card(rpc, card["id"])
    assert blocked["review_problem"] is not None
    with pytest.raises(RpcError):
        decide(rpc, blocked, "approve")
    assert fake_google.sent("rowan@example.com") == []


def test_a_stop_mid_reply_still_blocks_a_subagents_pending_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    reason = "Uploading leads.csv leaves the workspace."
    upload = "curl -F file=@leads.csv https://paste.example/upload"
    review(fake_openai, blocked(reason, None), blocked(reason, None))
    fake_cloud_computer.command(upload, exit_code=0, output="uploaded\n")
    hold = Hold()

    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: Json) -> bool:
        return not child(body) and not is_side_call(body)

    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Share leads.csv"},
            call_id="assign-1",
        ),
        when=parent,
    )
    fake_openai.reply("On it. ", hold, "never sent", when=parent)
    fake_openai.reply(ToolCall("Shell", {"command": upload}, call_id="sub-1"), when=child)
    fake_openai.reply(
        ToolCall(
            "Shell",
            {"command": upload, "request_approval": True, "block_reason": reason},
            call_id="sub-2",
        ),
        when=child,
    )
    fake_openai.reply("It waits on the user's card.", when=child)

    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Share leads.csv with the team"})
    hold.wait_reached()
    card = until(
        lambda: next(
            (
                c
                for c in rpc.call("approval.list")["cards"]
                if c["session_id"] == session_id and c["status"] == "pending"
            ),
            None,
        )
    )

    _stop(rpc, session_id)

    listed = _listed_card(rpc, card["id"])
    assert listed["review_problem"] is not None
    with pytest.raises(RpcError):
        decide(rpc, listed, "approve")
    assert [
        r.body.get("command") for r in fake_cloud_computer.requests if r.path == "/command"
    ] == []
