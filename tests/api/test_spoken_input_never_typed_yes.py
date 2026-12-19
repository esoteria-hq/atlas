"""Spoken input keeps voice approval rules even when the model calls a direct send."""

from contextlib import closing
from dataclasses import asdict

import pytest

from atlas.harness import rerun_state, task_authority
from atlas.store import spoken_approvals, tasks
from atlas.store.db import connect
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.api.test_meeting_recordings import register
from tests.api.test_page_asks import dan
from tests.api.test_ws_typed_yes import ACCOUNT, TO_SAM
from tests.api.test_ws_typed_yes import gmail as gmail
from tests.api.widgets import ask
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import allowed, review


def _draft(model: FakeOpenAI) -> None:
    model.reply(
        ToolCall("DraftExternalMessage", {"platform": "email", "account": ACCOUNT, **TO_SAM})
    )
    model.reply("The draft waits.")


def _send(model: FakeOpenAI) -> None:
    model.reply(ToolCall("SendEmail", {"account": ACCOUNT, **TO_SAM}))
    model.reply("Done.")


def _card(rpc: Rpc) -> Json:
    [card] = [
        c
        for c in rpc.call("approval.list", {"include_recent": True})["cards"]
        if c["kind"] == "email.send"
    ]
    return card


@pytest.mark.parametrize("entry", ["chat", "compose"])
def test_a_spoken_follow_up_cannot_become_an_unconfirmed_typed_send(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, entry: str
) -> None:
    _draft(fake_openai)
    if entry == "chat":
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Draft Sam a follow-up")
    else:
        session = rpc.call(
            "compose.submit", {"instruction": "Draft Sam a follow-up", "screen": {}}
        )["session_id"]
        rpc.events_until_complete(session_id=session)
    before = _card(rpc)
    _send(fake_openai)
    if entry == "chat":
        rpc.call(
            "prompt.submit",
            {
                "session_id": session,
                "text": "send it",
                "on_screen": {
                    "page": "Chats",
                    "card": {
                        "id": before["id"],
                        "kind": before["kind"],
                        "summary": before["summary"],
                    },
                },
            },
        )
    else:
        after = rpc.call("compose.submit", {"instruction": "send it", "screen": {}})
        assert after["session_id"] == session
    rpc.events_until_complete(session_id=session)

    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc)["status"] == "pending"
    assert _card(rpc)["lifecycle"].get("decided_by") is None


def test_latest_spoken_correction_does_not_borrow_the_original_typed_direction(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, handed: Handed
) -> None:
    session = rpc.call("session.create")["session_id"]
    _draft(fake_openai)
    rpc.submit(session, "Draft Sam a follow-up")
    hold = Hold()
    fake_openai.reply("One moment.", hold)
    _send(fake_openai)
    rpc.call("prompt.submit", {"session_id": session, "text": "Keep checking the draft"})
    hold.wait_reached()
    correct_while_held(rpc, session, "send it", hold, handed, on_screen={"page": "Chats"})
    rpc.events_until_complete(session_id=session)
    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc)["lifecycle"].get("decided_by") is None


@pytest.mark.parametrize("entry", ["page", "meeting"])
def test_page_spoken_follow_up_keeps_the_draft_waiting(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, entry: str
) -> None:
    if entry == "page":
        method, target = "page.ask", {"page": dan()}
    else:
        _, meeting = register(rpc)
        method, target = "meeting.ask", {"meeting_id": meeting}
    _draft(fake_openai)
    first = rpc.call(method, {**target, "text": "Draft Sam a follow-up"})
    rpc.events_until_complete(session_id=first["session_id"])
    _send(fake_openai)
    second = rpc.call(method, {**target, "text": "send it", "on_screen": {"page": "Meeting"}})
    assert second["session_id"] == first["session_id"]
    rpc.events_until_complete(session_id=first["session_id"])
    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc)["lifecycle"].get("decided_by") is None


@pytest.mark.parametrize("by", ["pressed", "spoken"])
def test_question_answer_preserves_whether_the_direction_was_spoken(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, by: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    _draft(fake_openai)
    rpc.submit(session, "Draft Sam a follow-up")
    fake_openai.reply(ask("Send Sam's exact draft?", ["send it", "keep waiting"]))
    rpc.submit(session, "Ask me which draft")
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]
    question = rpc.call("task.questions", {"task_id": task["id"]})["question_id"]
    _send(fake_openai)
    assert rpc.call(
        "task.answer",
        {
            "task_id": task["id"],
            "question_id": question,
            "text": "send it",
            "by": by,
        },
    )["accepted"]
    rpc.events_until_complete(session_id=session)
    assert len(fake_google.sent(ACCOUNT)) == (1 if by == "pressed" else 0)
    assert _card(rpc)["lifecycle"].get("decided_by") == ("typed" if by == "pressed" else None)


@pytest.mark.parametrize("policy", ["drafts_off", "always_allow", "allow_rule", "no_peer"])
def test_spoken_provenance_retains_the_users_normal_send_allowances(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, gmail: str, policy: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    before = None
    if policy != "no_peer":
        _draft(fake_openai)
        rpc.submit(session, "Draft Sam a follow-up")
        before = _card(rpc)
    if policy == "allow_rule":
        rule = "Send Sam follow-ups without asking"
        rpc.call("auto_review.add_rule", {"text": rule, "kind": "allow_automatically"})
        review(fake_openai, allowed(allow_rule=rule))
    elif policy != "no_peer":
        setting = {"drafts_off": True} if policy == "drafts_off" else {"level": "always_allow"}
        rpc.call(
            "permission_levels.set", {"connection_id": gmail, "action": "SendEmail", **setting}
        )
    fake_openai.reply(
        ToolCall("SendEmail", {"account": ACCOUNT, **TO_SAM, "body": "A new follow-up."})
    )
    fake_openai.reply("Done.")
    rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": "Send Sam this email now",
            "on_screen": {"page": "Chats"},
        },
    )
    rpc.events_until_complete(session_id=session)
    assert len(fake_google.sent(ACCOUNT)) == 1
    if policy != "no_peer":
        cards = rpc.call("approval.list", {"include_recent": True})["cards"]
        assert before is not None
        assert (
            next(card for card in cards if card["id"] == before["id"])["lifecycle"].get(
                "decided_by"
            )
            is None
        )


@pytest.mark.parametrize("kind", ["legacy", "typed", "spoken"])
def test_restored_snapshot_directions_only_mint_a_typed_yes_with_explicit_typed_provenance(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle, kind: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    _draft(fake_openai)
    rpc.submit(session, "Draft Sam a follow-up")
    hold = Hold()
    fake_openai.reply(hold, ToolCall("SendEmail", {"account": ACCOUNT, **TO_SAM}))
    fake_openai.reply("Done.")
    rpc.call("prompt.submit", {"session_id": session, "text": "Please send Sam the follow-up"})
    hold.wait_reached()
    try:
        with closing(connect()) as database:
            task = tasks.current(database, session)
            assert task is not None
            saved = asdict(task_authority.of(database, task))
            if kind == "legacy":
                del saved["user_directions"][-1]["input_kind"]
            else:
                saved["user_directions"][-1]["input_kind"] = kind
            restored = rerun_state.authority({"version": 2, "authority": saved})
            assert restored is not None
            rerun_state.directions(database, task.id, restored)
    finally:
        hold.release()
    rpc.events_until_complete(session_id=session)
    assert len(fake_google.sent(ACCOUNT)) == (1 if kind == "typed" else 0)
    assert _card(rpc)["lifecycle"].get("decided_by") == ("typed" if kind == "typed" else None)


def test_a_typed_answer_to_a_compose_question_keeps_its_own_input_kind(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    _draft(fake_openai)
    session = rpc.call("compose.submit", {"instruction": "Draft Sam a follow-up", "screen": {}})[
        "session_id"
    ]
    rpc.events_until_complete(session_id=session)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {
                        "question": "Send Sam's exact draft?",
                        "options": ["send it", "keep waiting"],
                    }
                ]
            },
        )
    )
    rpc.call("compose.submit", {"instruction": "Ask what I want next", "screen": {}})
    rpc.events_until_complete(session_id=session)
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]
    assert task["wait_reason"] == "answer"
    question = rpc.call("task.questions", {"task_id": task["id"]})["question_id"]
    _send(fake_openai)
    assert rpc.call(
        "task.answer",
        {
            "task_id": task["id"],
            "question_id": question,
            "text": "send it",
            "by": "pressed",
        },
    )["accepted"]
    rpc.events_until_complete(session_id=session)
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert _card(rpc)["lifecycle"]["decided_by"] == "typed"
    with closing(connect()) as database:
        assert spoken_approvals.counts(database).get("email.send", 0) == 0
