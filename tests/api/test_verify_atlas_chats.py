"""The verify-atlas skill's chat seed and the card tour's scripted chats run through the engine
as a model's would (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md,
docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md)."""

import asyncio
import base64
import hashlib
import importlib.util
import json
import runpy
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.integrations.providers import Providers
from atlas.store import db, tasks
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.google_accounts import connect_google
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import ADDRESS as COMPUTER_ADDRESS
from tests.fakes.fake_cloud_computer import KEY as COMPUTER_KEY
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import HANG_GUARD, until

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"
SEED = SKILL / "seed-question.py"
ADDRESS = "rep@verification.example"


def seeded(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *flags: str
) -> dict[str, str]:
    monkeypatch.setattr(sys, "argv", [str(SEED), *flags])
    runpy.run_path(str(SEED), run_name="__main__")
    return json.loads(capsys.readouterr().out)


def card_tour(fake: FakeOpenAI, issue: str = "issue-1") -> ModuleType:
    """A fresh copy of the card tour (its hold unreleased), its replies queued on `fake`."""
    specification = importlib.util.spec_from_file_location("card_tour", SKILL / "card_tour.py")
    assert specification and specification.loader
    tour = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(tour)
    tour.queue(fake, address=ADDRESS, issue=issue, team="team-1")
    return tour


def attach(rpc: Rpc, session: str, name: str, content: bytes) -> str:
    file_id = rpc.call(
        "message_file.start",
        {"session_id": session, "name": name, "media_type": "text/plain", "size": len(content)},
    )["file_id"]
    data = base64.b64encode(content).decode()
    rpc.call("message_file.write", {"file_id": file_id, "offset": 0, "data": data})
    digest = hashlib.sha256(content).hexdigest()
    rpc.call("message_file.finish", {"file_id": file_id, "sha256": digest})
    return file_id


def of(kind: str, events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == kind]


def test_the_seeded_chat_shows_atlas_message_and_waits_on_one_widget_question(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = seeded(monkeypatch, capsys)

    asked = rpc.call("task.questions", {"task_id": ids["task_id"]})
    [question] = asked["questions"]
    assert question["question"] == "Which contract version should the renewal follow?"
    assert question["options"] == ["Current", "Previous"]
    assert question["allow_custom"] is True
    [view] = rpc.call("task.list", {"task_id": ids["task_id"]})["tasks"]
    assert (view["status"], view["wait_reason"]) == ("waiting", "answer")
    history = rpc.call("session.history", {"session_id": ids["session_id"]})["messages"]
    assert [message["role"] for message in history] == ["rep", "atlas"]
    shown = [part for part in history[1]["parts"] if part["kind"] == "message"]
    assert [part["content"] for part in shown] == ["I've started the renewal from Acme's terms."]


def test_a_pick_on_the_seeded_question_reaches_the_model_as_its_value(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ids = seeded(monkeypatch, capsys)
    rpc.call("session.resume", {"session_id": ids["session_id"]})
    question = rpc.call("task.questions", {"task_id": ids["task_id"]})["question_id"]
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "On the current terms.", "end_turn": True})
    )

    rpc.call("task.answer", {"task_id": ids["task_id"], "question_id": question, "text": "Current"})
    rpc.events_until_complete(session_id=ids["session_id"])

    said = [item for item in conversation(fake_openai.requests[-1]) if item.get("role") == "user"]
    assert "Follow the current contract" in said[-1]["content"]


def test_the_seeded_draft_chat_shows_atlas_message_and_both_draft_cards(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = SKILL / "seed-chat-cards.py"
    monkeypatch.setattr(sys, "argv", [str(seed)])
    runpy.run_path(str(seed), run_name="__main__")
    session = json.loads(capsys.readouterr().out)["session_id"]

    history = rpc.call("session.history", {"session_id": session})["messages"]
    parts = history[-1]["parts"]
    assert [part["kind"] for part in parts] == ["approval", "approval", "message"]
    assert parts[-1]["content"] == "Both emails wait for your yes."
    assert {part["card"]["kind"] for part in parts[:2]} == {"email.send"}


def test_the_multi_select_seed_asks_who_signs_with_several_picks(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ids = seeded(monkeypatch, capsys, "--multi")

    [question] = rpc.call("task.questions", {"task_id": ids["task_id"]})["questions"]
    assert (question["question"], question["options"]) == (
        "Who should sign it?",
        ["Marcus", "Priya"],
    )
    assert question["multi_select"] is True


def test_the_tour_question_chat_says_a_message_then_asks_one_widget_that_ends_the_turn(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, tour.CHATS["questions"])

    assert [sent["content"] for sent in of("message.sent", events)] == [
        "I've started the renewal from Acme's terms."
    ]
    [asked] = of("questions.asked", events)
    assert [q["question"] for q in asked["questions"]] == [
        "Which contract version should the renewal follow?"
    ]
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]
    assert (task["status"], task["wait_reason"]) == ("waiting", "answer")


def test_the_tour_working_chat_holds_its_status_line_and_takes_words_and_a_file_mid_turn(
    rpc: Rpc, fake_openai: FakeOpenAI, handed: Handed
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": tour.CHATS["working"]})
    tour.WORKING.wait_reached()
    notes = attach(rpc, session, "renewal.txt", b"Acme renews on 30 November.")

    joined = correct_while_held(
        rpc, session, "Also check this note", tour.WORKING, handed, file_ids=[notes]
    )
    events = rpc.events_until_complete(session_id=session)

    assert joined["status"] == "redirected"
    assert [event["text"] for event in of("status_line.set", events)][0] == (
        "is reading the Acme renewal thread"
    )
    assert events[-2]["type"] == "status_line.cleared"
    told = json.dumps(conversation(fake_openai.requests[-1]))
    assert "Also check this note" in told and "renewal.txt" in told
    assert [sent["content"] for sent in of("message.sent", events)][-1].startswith(
        "Acme renews on 30 November"
    )


def test_the_tour_thanks_chat_is_answered_by_a_reaction_on_the_users_message(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, tour.CHATS["thanks"])

    [reaction] = of("message.reaction", events)
    assert reaction["emoji"] == "👍"
    assert not of("message.sent", events)
    history = rpc.call("session.history", {"session_id": session})["messages"]
    [rep] = [message for message in history if message["role"] == "rep"]
    assert rep["reaction"] == "👍"


def test_the_tour_helper_chat_says_a_helper_is_on_it_then_gives_its_result(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    first = rpc.submit(session, tour.CHATS["helper"])
    tour.HELPER.release()
    woken = rpc.events_until_complete(session_id=session)

    assert [sent["content"] for sent in of("message.sent", first)] == ["A helper is on it."]
    assert [sent["content"] for sent in of("message.sent", woken)] == ["Initech renews on 1 April."]


@pytest.mark.parametrize(
    "seed", ["seed-question.py", "seed-day.py", "seed-documents.py", "seed-cards-log.py"]
)
def test_a_seeded_task_is_never_up_for_the_engine_to_run(
    seed: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[str] = []
    finish = tasks.finish

    def looked_while_finishing(
        database: sqlite3.Connection, task: tasks.Task, *args: Any, **kwargs: Any
    ) -> None:
        with closing(db.connect()) as engine:
            seen.extend(ready.id for ready in tasks.ready(engine, now=time.time()))
        finish(database, task, *args, **kwargs)

    monkeypatch.setattr(tasks, "finish", looked_while_finishing)
    monkeypatch.setattr(sys, "argv", [str(SKILL / seed)])

    runpy.run_path(str(SKILL / seed), run_name="__main__")
    capsys.readouterr()

    assert seen == []


def test_every_meeting_decision_in_the_tour_wakes_a_reply_that_finishes(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, ADDRESS)
    tour = card_tour(fake_openai)
    tour.calendar(fake_google, ADDRESS, clock.now)
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, tour.CHATS["meetings"])
    cards = [request["card"] for request in of("approval.request", events)]
    assert len(cards) >= 2

    for card in cards:
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        rpc.events_until_complete(session_id=session)

    ended = {task["status"] for task in rpc.call("task.list", {"session_id": session})["tasks"]}
    assert "failed" not in ended


def test_the_tour_send_chat_leaves_the_email_to_priya_and_its_send_sends_it(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    connect_google(rpc, browser, fake_google, ADDRESS)
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, tour.CHATS["send"])
    [email] = [
        request["card"]
        for request in of("approval.request", events)
        if request["card"]["kind"] == "email.send"
    ]
    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "approve"})
    until(lambda: len(fake_google.sent(ADDRESS)) == 1)

    [sent] = fake_google.sent(ADDRESS)
    assert sent.message["To"] == "priya@acme.com"


def test_the_tour_connect_chat_shows_a_card_for_an_app_a_run_without_client_ids_offers(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, tour.CHATS["connect"])

    [card] = rpc.call("connect_card.list", {"session_id": session})["cards"]
    assert Providers().connectable(card["connector"])


def test_the_tour_connect_chat_finishes_after_not_now_without_exhausting_its_script(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, tour.CHATS["connect"])
    [card] = rpc.call("connect_card.list", {"session_id": session})["cards"]

    rpc.call("connect_card.not_now", {"card_id": card["id"]})
    rpc.events_until_complete(session_id=session)

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"


def test_the_tour_follow_ups_chat_leaves_one_card_group_sent_with_one_press(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """One card group (docs/adr/2026-11-09-one-card-for-many-approvals.md)."""
    connect_google(rpc, browser, fake_google, ADDRESS)
    tour = card_tour(fake_openai)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, tour.CHATS["follow_ups"])
    cards = [request["card"] for request in of("approval.request", events)]
    assert len(cards) == 3
    assert cards[0]["group"] is not None
    assert len({card["group"] for card in cards}) == 1

    rpc.call(
        "approval.decide_all",
        {"cards": [{"approval_id": card["id"]} for card in cards], "decision": "approve"},
    )
    until(lambda: len(fake_google.sent(ADDRESS)) == 3)

    assert sorted(sent.message["To"] for sent in fake_google.sent(ADDRESS)) == sorted(
        to for to, _name in tour.FOLLOW_UPS
    )


def test_sleeping_computer_holds_cleanup_again_after_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "path", [str(SKILL), *sys.path])
    specification = importlib.util.spec_from_file_location(
        "fixture_computer", SKILL / "fixture_computer.py"
    )
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)

    def delete_request(task_id: str) -> httpx.Request:
        return httpx.Request(
            "POST",
            f"{COMPUTER_ADDRESS}/tasks/delete",
            headers={"Authorization": f"Bearer {COMPUTER_KEY}"},
            json={"task_id": task_id, "session_id": "s-1", "trigger": "chat", "epoch": 1},
        )

    async def exercise() -> None:
        computer = module.SleepingComputer(lambda: True)

        computer.hold_cleanup("task-1")
        first = asyncio.create_task(computer.handle_async_request(delete_request("task-1")))
        await asyncio.sleep(0)
        assert "task-1" in computer.cleanup_reached
        assert not first.done()
        computer.release_cleanup()
        await asyncio.wait_for(first, timeout=HANG_GUARD)

        computer.hold_cleanup("task-2")
        second = asyncio.create_task(computer.handle_async_request(delete_request("task-2")))
        await asyncio.sleep(0)
        assert "task-2" in computer.cleanup_reached
        try:
            assert not second.done(), "second hold_cleanup returned immediately without waiting"
        finally:
            computer.release_cleanup()
            await asyncio.wait_for(second, timeout=HANG_GUARD)

    asyncio.run(exercise())
