"""Edit and regenerate over /ws: prompt.submit replacing a rep message and everything after it."""

from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.store.db import connect
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, conversation, prompt_sent

UNKNOWN_ZONE = "(UTC; the user's timezone is unknown)"


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def _id_of(rpc: Rpc, session_id: str, text: str) -> int:
    return next(m["id"] for m in _history(rpc, session_id) if m["text"] == text)


def _replace(rpc: Rpc, session_id: str, message_id: int, text: str) -> Json:
    """Submit `text` in place of the rep message `message_id`; returns the answer."""
    return rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": text,
            "truncate_before_message_id": message_id,
            "confirm_truncate": True,
        },
    )


def _summary(item: dict[str, Any]) -> tuple[str, str]:
    if item["type"] == "reasoning":
        return "reasoning", item["encrypted_content"]
    return item["role"], item["content"]


def test_an_edit_sends_openai_the_history_before_the_edited_message_then_the_new_text(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Acme renews in March.")
    fake_openai.reply(Reasoning("enc-2"), "Globex is stalled.")
    fake_openai.reply("Initech signs on Friday.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    rpc.submit(session_id, "And Globex?")
    clock.now = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)

    _replace(rpc, session_id, _id_of(rpc, session_id, "And Globex?"), "And Initech?")
    events = rpc.events_until_complete()

    first, _, edited = fake_openai.requests
    assert (
        prompt_sent(edited).split("\n\n[CURRENT TASK]")[0]
        == prompt_sent(first).split("\n\n[CURRENT TASK]")[0]
    )
    assert [_summary(item) for item in conversation(edited)] == [
        ("user", f"How is Acme doing?\n\n[Now: Friday, October 09, 2026, 15:00 {UNKNOWN_ZONE}]"),
        ("reasoning", "enc-1"),
        ("assistant", "Acme renews in March."),
        ("user", f"And Initech?\n\n[Now: Monday, October 12, 2026, 09:00 {UNKNOWN_ZONE}]"),
    ]
    assert events[-1]["payload"]["text"] == "Initech signs on Friday."


def test_after_an_edit_the_history_shows_the_new_text_and_reply_in_place_of_the_old(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for answer in ["Acme renews in March.", "Globex is stalled.", "Initech signs on Friday."]:
        fake_openai.reply(answer)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    rpc.submit(session_id, "And Globex?")
    before = _history(rpc, session_id)

    accepted = _replace(rpc, session_id, before[2]["id"], "And Initech?")
    rpc.events_until_complete()
    after = _history(rpc, session_id)

    assert [(m["role"], m["text"]) for m in after] == [
        ("rep", "How is Acme doing?"),
        ("atlas", "Acme renews in March."),
        ("rep", "And Initech?"),
        ("atlas", "Initech signs on Friday."),
    ]
    # Messages before the edit keep their ids; the answer names the new one.
    assert [m["id"] for m in after[:2]] == [m["id"] for m in before[:2]]
    assert accepted == {"status": "streaming", "message_id": after[2]["id"]}


def test_a_plain_submit_answers_with_the_id_the_history_lists_the_message_by(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    fake_openai.reply("It moved to April.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")

    accepted = rpc.call("prompt.submit", {"session_id": session_id, "text": "Did it move?"})
    rpc.events_until_complete()

    assert accepted["message_id"] == _id_of(rpc, session_id, "Did it move?")


def test_the_replaced_messages_stay_stored_and_are_never_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Acme renews in March.")
    fake_openai.reply(Reasoning("enc-2"), "Acme renews in April.")
    fake_openai.reply("Dana signs.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    _replace(rpc, session_id, _id_of(rpc, session_id, "How is Acme doing?"), "How is Acme now?")
    rpc.events_until_complete()

    rpc.submit(session_id, "Who signs?")

    assert [
        _summary(item)[1].split("\n")[0] for item in conversation(fake_openai.requests[-1])
    ] == [
        "How is Acme now?",
        "enc-2",
        "Acme renews in April.",
        "Who signs?",
    ]
    with closing(connect()) as db:
        stored = db.execute(
            "SELECT role, content, active FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
    assert stored == [
        ("user", "How is Acme doing?", 0),
        ("assistant", "Acme renews in March.", 0),
        ("user", "How is Acme now?", 1),
        ("assistant", "Acme renews in April.", 1),
        ("user", "Who signs?", 1),
        ("assistant", "Dana signs.", 1),
    ]


def test_regenerate_resubmits_the_last_rep_message_in_place_of_the_last_reply(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Acme renews in March.")
    fake_openai.reply("Acme renews in March, on the 14th.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    clock.now = datetime(2026, 10, 9, 15, 5, tzinfo=UTC)

    asked = _id_of(rpc, session_id, "How is Acme doing?")
    _replace(rpc, session_id, asked, "How is Acme doing?")
    events = rpc.events_until_complete()

    first, again = fake_openai.requests
    assert (
        prompt_sent(again).split("\n\n[CURRENT TASK]")[0]
        == prompt_sent(first).split("\n\n[CURRENT TASK]")[0]
    )
    # Only the message itself goes, with the time it was asked again.
    assert [_summary(item) for item in conversation(again)] == [
        ("user", f"How is Acme doing?\n\n[Now: Friday, October 09, 2026, 15:05 {UNKNOWN_ZONE}]"),
    ]
    assert events[-1]["payload"]["text"] == "Acme renews in March, on the 14th."
    assert [(m["role"], m["text"]) for m in _history(rpc, session_id)] == [
        ("rep", "How is Acme doing?"),
        ("atlas", "Acme renews in March, on the 14th."),
    ]


def _acme_session(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    """A session with one exchange: the rep asked about Acme and Atlas answered."""
    fake_openai.reply("Acme renews in March.")
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "How is Acme doing?")
    return session_id


def test_an_edit_without_the_confirm_flag_is_refused_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _acme_session(fake_openai, rpc)
    before = _history(rpc, session_id)

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "prompt.submit",
            {
                "session_id": session_id,
                "text": "How is Acme now?",
                "truncate_before_message_id": before[0]["id"],
            },
        )

    assert refused.value.code == -32602
    assert "confirm_truncate" in refused.value.message
    assert _history(rpc, session_id) == before
    assert len(fake_openai.requests) == 1


def _atlas_reply(rpc: Rpc, session_id: str) -> int:
    return _id_of(rpc, session_id, "Acme renews in March.")


def _another_sessions_message(rpc: Rpc, _session_id: str) -> int:
    other: str = rpc.call("session.create")["session_id"]
    rpc.submit(other, "And Globex?")
    return _id_of(rpc, other, "And Globex?")


def _a_replaced_message(rpc: Rpc, session_id: str) -> int:
    replaced = _id_of(rpc, session_id, "How is Acme doing?")
    _replace(rpc, session_id, replaced, "How is Acme doing?")
    rpc.events_until_complete()
    return replaced


def _no_such_message(_rpc: Rpc, _session_id: str) -> int:
    return 999


@pytest.mark.parametrize(
    "target", [_atlas_reply, _another_sessions_message, _a_replaced_message, _no_such_message]
)
def test_an_edit_of_anything_but_one_of_the_reps_messages_in_the_session_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, target: Callable[[Rpc, str], int]
) -> None:
    session_id = _acme_session(fake_openai, rpc)
    fake_openai.reply("Globex is stalled.")
    message_id = target(rpc, session_id)
    before = _history(rpc, session_id)
    sent = len(fake_openai.requests)

    with pytest.raises(RpcError) as refused:
        _replace(rpc, session_id, message_id, "How is Initech doing?")

    assert refused.value.code == -32602
    assert refused.value.message == (
        f"Message {message_id} is not one of the rep's in this session."
    )
    assert _history(rpc, session_id) == before
    assert len(fake_openai.requests) == sent


def test_an_edit_while_a_run_is_going_is_refused_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _acme_session(fake_openai, rpc)
    asked = _id_of(rpc, session_id, "How is Acme doing?")
    hold = Hold()
    fake_openai.reply("It moved ", hold, "to April.")
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Did it move?"})
    hold.wait_reached()  # The run is going, held mid-reply.

    with pytest.raises(RpcError) as refused:
        _replace(rpc, session_id, asked, "How is Acme now?")
    hold.release()
    rpc.events_until_complete()

    assert refused.value.code == 4009
    assert [m["text"] for m in _history(rpc, session_id)] == [
        "How is Acme doing?",
        "Acme renews in March.",
        "Did it move?",
        "It moved to April.",
    ]
