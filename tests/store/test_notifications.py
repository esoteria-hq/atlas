"""Only a card that waits on the user notifies, saying what it needs: once when it first needs
them, again only afresh."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime, time

import pytest

from atlas import config, paths
from atlas.config_proactivity import Hours, WritingFirst
from atlas.store import (
    action_reviews,
    approvals,
    attention_budget,
    connect_cards,
    connections,
    custom_mcp,
    execution_cards,
    notifications,
    routines,
    sessions,
    stuck_cards,
    tasks,
)
from atlas.store.db import connect
from atlas.store.waits import Wait

_STUCK: list[Wait] = [
    "sign-in",
    "budget",
    "quota",
    "stalled",
    "provider-exhausted",
    "context",
    "iterations",
    "connect",
    "try-again",
    "check-in",
    "resolved",
    "blocked",
]
_QUESTIONS: list[Wait] = ["answer", "reconciliation"]
_ATLAS_OWN: list[Wait] = [
    "routine-retry",
    "children",
    "command",
    "provider",
    "capacity",
    "checkpoint",
]
_TITLE = "ENG-42 changed in Linear"


def card_work(database: sqlite3.Connection, *, card: bool = True) -> tasks.Task:
    session = uuid.uuid4().hex
    source = "event" if card else "chat"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=1)
    sessions.set_title(database, session, "Pricing for Acme", source="llm")
    message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=1)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Look into the change",
        trigger="event" if card else "chat",
        toolset="proactive" if card else "chat",
        owner="runner",
        now=1,
    )
    if card:
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,1,'event','observation')",
            (task.id, _TITLE),
        )
    return task


def _card_waiting(database: sqlite3.Connection, wait: Wait) -> str:
    task = card_work(database)
    tasks.finish(database, task, "waiting", now=2, wait_reason=wait)
    tasks.finish(database, task, "waiting", now=3, wait_reason=wait)
    return task.id


def _ask(database: sqlite3.Connection, task_id: str, question: str) -> None:
    arguments = {"questions": [{"question": question, "options": ["Yes", "No"]}]}
    database.execute(
        "INSERT INTO task_steps VALUES(?,?,'AskUserQuestion',?,'completed','{}')",
        (task_id, uuid.uuid4().hex, json.dumps(arguments)),
    )


def _told(database: sqlite3.Connection, now: float) -> list[tuple[str, str]]:
    notices = notifications.claim(database, "mac", None, now)
    notifications.acknowledge(database, "mac", [str(n["id"]) for n in notices])
    return [(str(n["kind"]), str(n["heading"])) for n in notices]


@pytest.mark.parametrize("wait", _STUCK)
def test_work_that_cant_go_on_without_the_rep_notifies_once_as_stuck(wait: Wait) -> None:
    with closing(connect()) as database:
        card = _card_waiting(database, wait)
        [notice] = notifications.claim(database, "mac", None, 4)
        assert (notice["task_id"], notice["kind"], notice["heading"]) == (card, "stuck", _TITLE)


@pytest.mark.parametrize("wait", _QUESTIONS)
def test_work_asking_the_rep_to_choose_notifies_once_as_a_question(wait: Wait) -> None:
    with closing(connect()) as database:
        _card_waiting(database, wait)
        assert _told(database, 4) == [("question", _TITLE)]


@pytest.mark.parametrize("wait", _ATLAS_OWN)
def test_atlas_own_waits_never_notify(wait: Wait) -> None:
    with closing(connect()) as database:
        _card_waiting(database, wait)
        assert notifications.claim(database, "mac", None, 4) == []


def test_a_question_is_told_once_by_its_words_and_again_only_for_a_new_one() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        _ask(database, task.id, "Which term should I quote?")
        tasks.finish(database, task, "waiting", now=2, wait_reason="answer")
        notifications.record(database, task.id, 3)
        assert _told(database, 4) == [("question", "Which term should I quote?")]
        notifications.record(database, task.id, 5)
        assert _told(database, 6) == []
        _ask(database, task.id, "Which delivery date should I quote?")
        notifications.record(database, task.id, 7)
        assert _told(database, 8) == [("question", "Which delivery date should I quote?")]


def test_a_chat_question_names_its_question_and_a_chat_wait_names_the_chat() -> None:
    with closing(connect()) as database:
        asking = card_work(database, card=False)
        _ask(database, asking.id, "Should I include last quarter?")
        tasks.finish(database, asking, "waiting", now=2, wait_reason="answer")
        signing = card_work(database, card=False)
        tasks.finish(database, signing, "waiting", now=2, wait_reason="sign-in")
        assert sorted(_told(database, 3)) == [
            ("question", "Should I include last quarter?"),
            ("stuck", "Pricing for Acme"),
        ]


def test_work_with_no_card_and_no_chat_to_open_never_notifies() -> None:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="round", model="gpt-6-luna", now=1)
        message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=1)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="[Atlas's round. Not a message from the user.]\nThe round for Thursday.",
            trigger="round",
            toolset="round",
            owner="runner",
            now=1,
        )
        tasks.finish(database, task, "waiting", now=2, wait_reason="stalled")
        notifications.record(database, task.id, 3)
        assert notifications.claim(database, "mac", None, 4) == []


def test_a_chats_connect_card_is_told_as_stuck_by_its_own_heading() -> None:
    with closing(connect()) as database:
        asking = card_work(database, card=False)
        _ask(database, asking.id, "Should I include last quarter?")
        database.execute(
            "INSERT INTO task_steps VALUES(?,?,'AskToConnect',?,'completed','{}')",
            (asking.id, uuid.uuid4().hex, json.dumps({"connector": "hubspot", "why": "a deal"})),
        )
        tasks.finish(database, asking, "waiting", now=2, wait_reason="answer")
        assert _told(database, 3) == [("stuck", "Connect HubSpot")]


def test_a_question_asked_after_a_connect_card_is_told_as_the_question() -> None:
    with closing(connect()) as database:
        asking = card_work(database, card=False)
        database.execute(
            "INSERT INTO task_steps VALUES(?,?,'AskToConnect',?,'completed','{}')",
            (asking.id, uuid.uuid4().hex, json.dumps({"connector": "hubspot", "why": "a deal"})),
        )
        _ask(database, asking.id, "Should I include last quarter?")
        tasks.finish(database, asking, "waiting", now=2, wait_reason="answer")
        assert _told(database, 3) == [("question", "Should I include last quarter?")]


def test_a_document_that_put_up_a_connect_card_is_told_as_stuck_by_the_cards_heading() -> None:
    with closing(connect()) as database:
        asking = card_work(database, card=False)
        call = uuid.uuid4().hex
        database.execute(
            "INSERT INTO task_steps VALUES(?,?,'WriteDocument','{}','completed','{}')",
            (asking.id, call),
        )
        connect_cards.ask(
            database,
            session_id=asking.session_id,
            tool_call_id=call,
            connector="google",
            why="to put the plan in your drive",
            now=2,
            task_id=asking.id,
        )
        tasks.finish(database, asking, "waiting", now=2, wait_reason="answer")
        assert _told(database, 3) == [("stuck", "Connect Google")]


def test_a_connect_card_for_a_lost_custom_connection_is_told_by_its_own_name() -> None:
    with closing(connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://crm.example/mcp",
            auth="oauth",
            tools=[],
            now=1,
        )
        crm = connections.find_connection(database, saved.id)
        assert crm is not None
        connections.mark_needs_reconnect(database, crm, "Sign in again.")
        asking = card_work(database, card=False)
        database.execute(
            "INSERT INTO task_steps VALUES(?,?,'AskToConnect',?,'completed','{}')",
            (asking.id, uuid.uuid4().hex, json.dumps({"connector": "custom_mcp", "why": "a deal"})),
        )
        tasks.finish(database, asking, "waiting", now=2, wait_reason="answer")
        assert _told(database, 3) == [("stuck", "Connect Company CRM")]


def test_a_stuck_card_is_told_once_and_again_only_for_a_new_reason() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        stuck_cards.stuck(database, task.id, "HubSpot stopped answering.", now=2)
        stuck_cards.stuck(database, task.id, "HubSpot stopped answering.", now=3)
        assert _told(database, 4) == [("stuck", _TITLE)]
        stuck_cards.stuck(database, task.id, "HubSpot stopped answering.", now=5)
        assert _told(database, 6) == []
        stuck_cards.stuck(database, task.id, "The deal was deleted in HubSpot.", now=7)
        assert _told(database, 8) == [("stuck", _TITLE)]


def test_a_card_needing_the_rep_twice_before_they_saw_it_is_one_notice_saying_what_is_open() -> (
    None
):
    with closing(connect()) as database:
        task = card_work(database)
        stuck_cards.stuck(database, task.id, "HubSpot stopped answering.", now=2)
        _ask(database, task.id, "Should I try Salesforce instead?")
        tasks.finish(database, task, "waiting", now=3, wait_reason="answer")
        assert _told(database, 4) == [("stuck", _TITLE)]
        stuck_cards.clear(database, [task.id])
        _ask(database, task.id, "Which owner should the deal have?")
        notifications.record(database, task.id, 5)
        assert _told(database, 6) == [("question", "Which owner should the deal have?")]


def test_a_stuck_notice_still_says_stuck_after_a_yes_is_asked_for_too() -> None:
    with closing(connect()) as database:
        task = _card_waiting(database, "sign-in")
        notifications.tell(database, task, "approval", 4)
        assert _told(database, 5) == [("stuck", _TITLE)]


def test_a_notice_whose_need_closed_before_a_device_claimed_it_is_never_shown() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        _ask(database, task.id, "Which term should I quote?")
        tasks.finish(database, task, "waiting", now=2, wait_reason="answer")
        database.execute("UPDATE tasks SET status='ready',wait_reason=NULL WHERE id=?", (task.id,))
        assert _told(database, 3) == []


def test_an_answered_question_never_heads_a_later_did_it_go_through_notice() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        _ask(database, task.id, "Which term should I quote?")
        tasks.finish(database, task, "waiting", now=2, wait_reason="answer")
        assert _told(database, 3) == [("question", "Which term should I quote?")]
        database.execute(
            "UPDATE tasks SET wait_reason='reconciliation',last_notice=NULL WHERE id=?", (task.id,)
        )
        notifications.record(database, task.id, 4)
        assert _told(database, 5) == [("question", _TITLE)]


def test_a_finished_run_never_notifies_and_its_card_still_reaches_home() -> None:
    with closing(connect()) as database:
        work = card_work(database)
        tasks.finish(database, work, "completed", now=2, result="Acme renewed for two years.")
        chat = card_work(database, card=False)
        tasks.finish(database, chat, "completed", now=2, result="Here is the pricing.")
        failed = card_work(database, card=False)
        tasks.finish(database, failed, "failed", now=2, result="The model refused.")
        card = execution_cards.find(database, work.id)
        assert card is not None and card.visible
        assert notifications.claim(database, "mac", None, 3) == []


def test_a_completed_scheduled_brief_notifies_once_under_may_ring() -> None:
    now = datetime(2026, 10, 9, 14, 0, tzinfo=UTC).timestamp()
    with closing(connect()) as database:
        routines.save(
            database,
            routine_id="brief:morning",
            name="Morning brief",
            instruction="Prepare morning brief.",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=now,
        )
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt-6-luna", now=now)
        message = sessions.add_message(
            database, session, sessions.Message("user", "Brief"), now=now
        )
        work = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Morning brief",
            trigger="event",
            toolset="brief",
            owner="runner",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,'brief:morning','Morning brief',?,'routine','')",
            (work.id, now),
        )
        tasks.finish(database, work, "completed", now=now + 10, result="Three calls today.")
        assert _told(database, now + 11) == [("message", "Morning brief")]
        notifications.record(database, work.id, now + 12)
        notifications.shown(database, work.id, now + 13)
        assert _told(database, now + 14) == []


def test_an_atlas_initiated_finding_with_communication_notifies_once() -> None:
    now = datetime(2026, 10, 9, 14, 0, tzinfo=UTC).timestamp()
    with closing(connect()) as database:
        work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title=?,communication=? WHERE task_id=?",
            ("SF flight boarding warning", "Passport check required before gate close.", work.id),
        )
        tasks.finish(database, work, "completed", now=now, result="Done.")
        assert _told(database, now + 1) == [("message", "SF flight boarding warning")]
        notifications.record(database, work.id, now + 2)
        notifications.shown(database, work.id, now + 3)
        assert _told(database, now + 4) == []


def test_finding_notifications_respect_quiet_limit_hours_and_attention_budget() -> None:
    day = datetime(2026, 10, 9, tzinfo=UTC)
    config.save_rep_timezone("UTC")
    config.save_writing_first(
        WritingFirst(hours=Hours(start=time(9), end=time(20)), notifications_a_day=1)
    )
    with closing(connect()) as database:
        quiet_work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title='Quiet finding',communication='FYI.' WHERE task_id=?",
            (quiet_work.id,),
        )
        notifications.quiet(
            database, quiet_work.id, "low priority", day.replace(hour=10).timestamp()
        )
        tasks.finish(
            database, quiet_work, "completed", now=day.replace(hour=10).timestamp(), result="Done."
        )
        assert _told(database, day.replace(hour=10, minute=1).timestamp()) == []

        suppressed = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title='Declined topic',communication='Update.' "
            "WHERE task_id=?",
            (suppressed.id,),
        )
        attention_budget.mark_declined(
            database,
            suppressed.id,
            topic_key="topic:declined-topic",
            topic_label="Declined topic",
            start_cooldown=False,
            now=day.replace(hour=9).timestamp(),
        )
        tasks.finish(
            database, suppressed, "completed", now=day.replace(hour=10).timestamp(), result="Done."
        )
        assert _told(database, day.replace(hour=10, minute=2).timestamp()) == []

        early = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title='Early finding',communication='Arrived before 9.' "
            "WHERE task_id=?",
            (early.id,),
        )
        tasks.finish(
            database, early, "completed", now=day.replace(hour=7).timestamp(), result="Done."
        )
        assert _told(database, day.replace(hour=7, minute=5).timestamp()) == []
        assert _told(database, day.replace(hour=9).timestamp()) == [("message", "Early finding")]

        over_limit = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title='Second finding',communication='Past limit.' "
            "WHERE task_id=?",
            (over_limit.id,),
        )
        tasks.finish(
            database, over_limit, "completed", now=day.replace(hour=11).timestamp(), result="Done."
        )
        assert _told(database, day.replace(hour=11, minute=1).timestamp()) == []

        urgent_work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET title='Urgent finding',communication='Gate closes in 20m.' "
            "WHERE task_id=?",
            (urgent_work.id,),
        )
        notifications.urgent(
            database, urgent_work.id, "Gate closes soon.", day.replace(hour=12).timestamp()
        )
        tasks.finish(
            database, urgent_work, "completed", now=day.replace(hour=12).timestamp(), result="Done."
        )
        assert _told(database, day.replace(hour=12, minute=1).timestamp()) == [
            ("message", "Urgent finding")
        ]


def test_quiet_muted_rep_and_pending_review_cards_never_emit_finished_message_notice() -> None:
    now = datetime(2026, 10, 9, 14, 0, tzinfo=UTC).timestamp()
    paths.config_file().write_text("proactivity:\n  daily_notifications: 10\n")
    with closing(connect()) as database:
        kept_quiet = card_work(database)
        database.execute(
            "UPDATE execution_cards SET communication='Quiet run.' WHERE task_id=?",
            (kept_quiet.id,),
        )
        execution_cards.keep_quiet(database, kept_quiet.id)
        tasks.finish(database, kept_quiet, "completed", now=now, result="Done.")

        rep_work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET origin_kind='rep',communication='User asked.' "
            "WHERE task_id=?",
            (rep_work.id,),
        )
        tasks.finish(database, rep_work, "completed", now=now, result="Done.")

        muted_id = "muted-routine"
        routines.save(
            database,
            routine_id=muted_id,
            name="Muted check",
            instruction="Check",
            schedule=None,
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=now,
        )
        database.execute("UPDATE routines SET muted=1 WHERE id=?", (muted_id,))
        muted_work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET routine_id=?,origin_kind='routine',"
            "communication='Muted update.' WHERE task_id=?",
            (muted_id, muted_work.id),
        )
        tasks.finish(database, muted_work, "completed", now=now, result="Done.")

        review_work = card_work(database)
        database.execute(
            "UPDATE execution_cards SET communication='Prepared a draft.' WHERE task_id=?",
            (review_work.id,),
        )
        draft = approvals.create_card(
            database,
            session_id=review_work.session_id,
            tool_call_id=uuid.uuid4().hex,
            connection_id=None,
            account="sam@example.com",
            kind="email.send",
            payload={"to": ["sam@example.com"], "subject": "Hi", "body": "Draft"},
            summary="Send email",
            now=now,
        )
        action_reviews.bind(database, draft.id, review_work)
        tasks.finish(database, review_work, "completed", now=now, result="Done.")

        assert _told(database, now + 1) == []
