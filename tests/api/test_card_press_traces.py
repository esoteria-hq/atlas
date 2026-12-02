"""What a card's press carried out is in the Trace of the run that proposed the card: the send as
the provider took or refused it, a Deny, when it was decided and when it ended, shown by `atlas
trace show` and `atlas trace timeline`, and sent to Langfuse once, final, as one more step of that
run's trace (`.scratch/langfuse-live/issues/19-a-card-press-is-in-its-runs-trace.md`)."""

import asyncio
import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths, trace_timeline, trace_view
from atlas.connections.reach import Using
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import approvals, db, run_marks, runs, sessions, traces
from atlas.store.sessions import delete_session
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.proactive.test_trace_deletion_races import HeldLangfuse
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "sam@acmecloud.com"
TO_PRIYA = {
    "to": ["priya@northwind.io"],
    "subject": "Q1 pricing after the pilot",
    "body": "Hi Priya,\n\nFree for 20 minutes on Thursday?",
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def _drafted(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    """A chat turn that drafts the email to Priya and answers; its session and the card."""
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here's the reply to Priya."}),
        ToolCall("email_send", TO_PRIYA, call_id="call-1"),
    )
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft a reply to Priya with the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    return session, card


def _proposing_run(session: str) -> runs.Run:
    with closing(db.connect()) as database:
        found = [run for run in runs.recent(database) if run.session_id == session]
    return found[-1]


def _decided(
    fake_openai: FakeOpenAI, rpc: Rpc, card: Json, decision: str = "approve"
) -> list[traces.TracedTool]:
    """The user's decision on `card` and what the proposing run's Trace then holds of the card,
    once it holds anything."""
    fake_openai.reply(ToolCall("SendToUser", {"content": "Done.", "end_turn": True}))
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": decision})
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        with closing(db.connect()) as database:
            run = _proposing_run(card["session_id"])
            pressed = [t for t in traces.tool_calls(database, run.id) if t.name == "email.send"]
        if pressed:
            return pressed
        time.sleep(0.05)
    raise AssertionError(f"card {card['id']}'s press never reached its run's Trace")


def test_a_send_gmail_refused_is_a_failed_step_of_the_run_that_proposed_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    session, card = _drafted(fake_openai, rpc)
    fake_google.refuse_gmail(ACCOUNT, 400)
    clock.now += timedelta(minutes=3)
    pressed_at = clock.now.timestamp()

    [step] = _decided(fake_openai, rpc, card)

    assert step.name == "email.send"
    assert not step.ok
    assert step.arguments["subject"] == "Q1 pricing after the pilot"
    assert step.arguments["to"] == ["priya@northwind.io"]
    said = json.loads(step.output)
    assert said["status"] == "failed" and said["problem"]
    assert said["problem"] in step.summary
    assert step.started_at == pressed_at
    run = _proposing_run(session)
    with closing(db.connect()) as database:
        assert run_marks.marks_of(database, run.id).get("tool_failure") == 1
        shown = trace_view.shown(database, run)
    assert "carried out on its card's press" in shown
    assert f"email.send {step.call_id}" in shown
    assert said["problem"] in shown


def test_a_send_that_went_is_one_step_that_worked(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _drafted(fake_openai, rpc)

    [step] = _decided(fake_openai, rpc, card)

    assert len(fake_google.sent(ACCOUNT)) == 1
    assert step.ok and json.loads(step.output)["status"] == "sent"
    with closing(db.connect()) as database:
        run = _proposing_run(session)
        assert "tool_failure" not in run_marks.marks_of(database, run.id)
        # Published again and again as it settles: one step still.
        recorded = [tool for tool in traces.tool_calls(database, run.id) if tool == step]
    assert len(recorded) == 1


def test_a_deny_is_how_the_proposal_ended_in_its_runs_trace(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _session, card = _drafted(fake_openai, rpc)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    pressed: list[traces.TracedTool] = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        with closing(db.connect()) as database:
            run = _proposing_run(card["session_id"])
            pressed = [t for t in traces.tool_calls(database, run.id) if t.name == "email.send"]
        if pressed:
            break
        time.sleep(0.05)
    [step] = pressed

    assert not step.ok
    assert json.loads(step.output)["outcome"] == "dismissed"
    assert fake_google.sent(ACCOUNT) == []


def test_a_card_made_outside_any_run_records_nothing_and_still_goes(
    rpc: Rpc, connected: str, fake_google: FakeGoogle
) -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "routine-run", source="job", model="m", now=1791558000)
        card = approvals.create_card(
            database,
            session_id="routine-run",
            tool_call_id="routine-call",
            connection_id=connected,
            account=ACCOUNT,
            kind="email.send",
            payload={**TO_PRIYA, "cc": [], "bcc": [], "attachments": []},
            summary="Email to priya@northwind.io: Q1 pricing after the pilot",
            now=1791558000,
        )

    rpc.call("approval.decide", {"approval_id": card.id, "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline and not fake_google.sent(ACCOUNT):
        time.sleep(0.05)

    assert len(fake_google.sent(ACCOUNT)) == 1
    with closing(db.connect()) as database:
        (held,) = database.execute("SELECT count(*) FROM trace_tool_calls").fetchone()
    assert held == 0


def test_the_timeline_says_when_a_card_was_decided_and_when_it_ended_and_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    start = clock.now.timestamp()
    _session, card = _drafted(fake_openai, rpc)
    fake_google.refuse_gmail(ACCOUNT, 400)
    clock.now += timedelta(minutes=3)

    [step] = _decided(fake_openai, rpc, card)

    with closing(db.connect()) as database:
        told = trace_timeline.timeline(database, since=start)
    problem = json.loads(step.output)["problem"]
    assert f"{trace_view.when(step.started_at)}  card email.send decided (pressed)" in told
    assert f"{trace_view.when(step.ended_at)}  card email.send ended failed: {problem}" in told


def _looks(fake_langfuse: FakeLangfuse, clock: MovableClock) -> None:
    """One look of the worker, which copies the Traces waiting, a day on."""
    later = MovableClock(clock.now + timedelta(days=1))
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(db.connect()) as database:
        asyncio.run(Worker(database, Providers(), later, kinds={}, after_look=[copy]).look())


def _named(spans: list[Json], name: str) -> list[Json]:
    return [span for span in spans if span["name"] == name]


def test_a_press_after_its_run_reached_langfuse_sends_only_its_own_step(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_langfuse: FakeLangfuse,
    clock: MovableClock,
) -> None:
    session, card = _drafted(fake_openai, rpc)
    run = _proposing_run(session)
    _looks(fake_langfuse, clock)
    before = fake_langfuse.traces()[run.id]
    fake_google.refuse_gmail(ACCOUNT, 400)

    _decided(fake_openai, rpc, card)
    _looks(fake_langfuse, clock)
    _looks(fake_langfuse, clock)

    after = fake_langfuse.traces()[run.id]
    assert after[: len(before)] == before
    [step] = after[len(before) :]
    assert step["name"] == "email.send"
    assert step["parentSpanId"] == run.id[:16]
    said = {each["key"]: next(iter(each["value"].values())) for each in step["attributes"]}
    assert said["langfuse.session.id"] == session and said["langfuse.user.id"] == "dana"
    assert said["langfuse.observation.level"] == "WARNING"
    # The tool_failure mark it raised reaches Langfuse as a score.
    assert any(
        score["traceId"] == run.id and score["name"] == "tool_failure"
        for score in fake_langfuse.scores
    )


def test_a_press_before_its_run_reached_langfuse_goes_with_the_run_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_langfuse: FakeLangfuse,
    clock: MovableClock,
) -> None:
    session, card = _drafted(fake_openai, rpc)
    run = _proposing_run(session)

    _decided(fake_openai, rpc, card)
    _looks(fake_langfuse, clock)
    _looks(fake_langfuse, clock)

    assert len(_named(fake_langfuse.traces()[run.id], "email.send")) == 1


def test_a_press_whose_chat_was_deleted_sends_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_langfuse: FakeLangfuse,
    clock: MovableClock,
) -> None:
    session, card = _drafted(fake_openai, rpc)
    run = _proposing_run(session)
    _looks(fake_langfuse, clock)
    sent = len(fake_langfuse.traces()[run.id])
    _decided(fake_openai, rpc, card)
    with closing(db.connect()) as database:
        delete_session(database, session)

    _looks(fake_langfuse, clock)

    assert len(fake_langfuse.traces()[run.id]) == sent
    assert run.id in fake_langfuse.deleted


def _press_kept(card: Json, *, final: bool) -> traces.TracedTool:
    """The press of `card` its proposing run's Trace keeps, once it is `final` (or not)."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        with closing(db.connect()) as database:
            run = _proposing_run(card["session_id"])
            for tool in traces.tool_calls(database, run.id):
                if tool.name == "email.send" and json.loads(tool.output)["final"] is final:
                    return tool
        time.sleep(0.05)
    raise AssertionError(f"card {card['id']}'s press never reached its run's Trace, final {final}")


def test_a_press_recorded_while_its_run_was_being_sent_still_arrives_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_langfuse: FakeLangfuse,
    clock: MovableClock,
) -> None:
    session, card = _drafted(fake_openai, rpc)
    run = _proposing_run(session)
    held = HeldLangfuse(uncertain=False)

    async def press_while_sending() -> None:
        with closing(db.connect()) as database:
            using = Using(database, Providers(), lambda: clock.now + timedelta(days=1))
            copy = trace_copy.copier(http=held.client)
            sending = asyncio.ensure_future(copy(using))
            await asyncio.wait_for(held.entered.wait(), timeout=HANG_GUARD)
            fake_openai.reply(ToolCall("SendToUser", {"content": "Done.", "end_turn": True}))
            rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
            _press_kept(card, final=True)
            held.release.set()
            await sending
            await copy(using)
            await copy(using)

    asyncio.run(press_while_sending())

    assert len(_named(held.traces()[run.id], "email.send")) == 1


def test_a_send_atlas_cant_tell_went_reaches_langfuse_once_final_after_the_user_says_it_went(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_langfuse: FakeLangfuse,
    clock: MovableClock,
) -> None:
    session, card = _drafted(fake_openai, rpc)
    run = _proposing_run(session)
    fake_google.lose_send_response = True
    # Nor can Gmail say afterwards whether it went.
    fake_google.fail_gmail_after(ACCOUNT, 0, 503)
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _press_kept(card, final=False)
    _looks(fake_langfuse, clock)
    assert _named(fake_langfuse.traces()[run.id], "email.send") == []

    deadline = time.monotonic() + HANG_GUARD
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    while not any(s["status"] == "uncertain" for s in task["steps"]):
        assert time.monotonic() < deadline, "the send never waited on the user's word"
        time.sleep(0.05)
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    [step] = [s for s in task["steps"] if s["status"] == "uncertain"]
    fake_openai.reply("Thanks, I'll log it as sent.")
    assert rpc.call(
        "task.resolve",
        {
            "task_id": task["id"],
            "call_id": step["call_id"],
            "outcome": "completed",
            "receipt": "I see it in my Sent folder.",
        },
    ) == {"accepted": True}
    kept = _press_kept(card, final=True)
    _looks(fake_langfuse, clock)
    _looks(fake_langfuse, clock)

    assert kept.ok and json.loads(kept.output)["status"] == "sent"
    [sent] = _named(fake_langfuse.traces()[run.id], "email.send")
    said = {each["key"]: next(iter(each["value"].values())) for each in sent["attributes"]}
    assert json.loads(json.loads(said["langfuse.observation.output"])) == json.loads(kept.output)
