"""A Comeback that ended leaving nothing of its own waiting on the user is passed over where the
chat's newest turn is read
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from contextlib import closing

import pytest

from atlas.store import chat_turns, comebacks, sessions, tasks
from atlas.store.db import connect
from tests.store.comeback_turns import DUE, came_back, chats_item, drafted, sends

LATER = DUE + 600


@pytest.mark.parametrize("ending", ["silent", "spoke", "failed", "let go"])
def test_a_card_an_earlier_turn_left_waiting_keeps_the_chat_needing_the_user(ending: str) -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        drafted(database, chat)
        assert chat_turns.marks(database, now=DUE) == {chat.session_id: "needs_you"}
        turn = came_back(database, chat, item.id, DUE)

        if ending == "spoke":
            sends(database, turn, "The Harbour dropped to €180.")
        if ending == "failed":
            assert tasks.finish(database, turn, "failed", now=LATER)
        elif ending == "let go":
            assert tasks.finish(database, turn, "stopped", now=LATER)
        else:
            assert tasks.finish(database, turn, "completed", now=LATER)

        assert chat_turns.marks(database, now=LATER) == {chat.session_id: "needs_you"}
        assert chat_turns.open_now(database, chat.session_id, now=LATER)
        shown = comebacks.latest_shown(database, chat.session_id)
        assert shown is not None and shown.id == chat.id


def test_a_comebacks_own_waiting_card_marks_its_chat() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE)
        drafted(database, turn)

        assert tasks.finish(database, turn, "completed", now=LATER)

        assert chat_turns.marks(database, now=LATER) == {chat.session_id: "needs_you"}
        shown = comebacks.latest_shown(database, chat.session_id)
        assert shown is not None and shown.id == turn.id


def test_a_comeback_at_work_marks_its_chat_working_over_an_earlier_waiting_card() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        drafted(database, chat)
        came_back(database, chat, item.id, DUE)

        assert chat_turns.marks(database, now=DUE + 1) == {chat.session_id: "working"}


def test_the_users_own_later_turn_reads_as_before() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        drafted(database, chat)
        typed = sessions.add_message(
            database, chat.session_id, sessions.Message("user", "Which one is quieter?"), now=DUE
        )
        turn = tasks.begin(
            database,
            session_id=chat.session_id,
            message_id=typed,
            instruction="Which one is quieter?",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=DUE,
        )
        assert tasks.finish(database, turn, "completed", now=LATER)

        assert chat_turns.marks(database, now=LATER) == {}
        shown = comebacks.latest_shown(database, chat.session_id)
        assert shown is not None and shown.id == turn.id
        assert comebacks.destination(database, item) == comebacks.Comeback(chat.session_id)


def test_a_finished_comeback_does_not_hold_the_next_one() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE)
        assert tasks.finish(database, turn, "completed", now=LATER)

        assert comebacks.destination(database, item) == comebacks.Comeback(chat.session_id)


def test_latest_shown_ignores_superseded_and_older_terminal_task_before_posted_message() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "sess-posted", source="chat", model="gpt-5.4", now=DUE)
        wake_id = sessions.add_message(
            database,
            "sess-posted",
            sessions.Message(
                "user",
                "[BackgroundTaskCompletion] failed wake",
                display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
            ),
            now=DUE,
        )
        failed = tasks.begin(
            database,
            session_id="sess-posted",
            message_id=wake_id,
            instruction="failed wake",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=DUE,
        )
        assert tasks.finish(database, failed, "failed", now=DUE + 1)
        shown = comebacks.latest_shown(database, "sess-posted")
        assert shown is not None and shown.id == failed.id

        sessions.add_message(
            database,
            "sess-posted",
            sessions.Message(
                "assistant",
                "**Update**\n\nPosted directly.",
                display_metadata=sessions.DisplayMetadata(posted=True),
            ),
            now=DUE + 2,
        )
        assert comebacks.latest_shown(database, "sess-posted") is None

        live_msg = sessions.add_message(
            database, "sess-posted", sessions.Message("user", "Follow up"), now=DUE + 3
        )
        running = tasks.begin(
            database,
            session_id="sess-posted",
            message_id=live_msg,
            instruction="Follow up",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=DUE + 3,
        )
        assert comebacks.latest_shown(database, "sess-posted") == running
