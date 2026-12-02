"""The run a decision reads is built from the task and its root: a Subagent of a Round is told
from the Round's own run, the user's chat request from Atlas's own work, and a context given
another task reads that task's run."""

import sqlite3
import uuid
from contextlib import closing
from dataclasses import replace

from atlas.memory.store import MemoryStore
from atlas.store import run_kind, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Source
from atlas.tools.registry import ToolContext

NOW = 1791532800.0


def _task(
    database: sqlite3.Connection,
    *,
    trigger: str,
    source: Source,
    parent: tasks.Task | None = None,
    subagent_type: str | None = None,
) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger=trigger,
        toolset="child" if parent else "chat",
        owner="runner",
        now=NOW,
        parent_id=parent.id if parent else None,
        subagent_type=subagent_type,
    )


def test_a_rounds_subagent_is_in_the_round_but_is_not_the_round() -> None:
    with closing(connect()) as database:
        the_round = _task(database, trigger="round", source="round")
        check = _task(
            database, trigger="job", source="job", parent=the_round, subagent_type="openItemCheck"
        )

        own = run_kind.of(database, the_round, decided_card=False)
        its_check = run_kind.of(database, check, decided_card=False)

    assert own.round and own.in_a_round and not own.subagent
    assert its_check.subagent and its_check.subagent_type == "openItemCheck"
    assert its_check.in_a_round and not its_check.round
    assert its_check.session == "round"
    assert not its_check.users_words


def test_the_users_chat_request_is_theirs_and_in_the_chat() -> None:
    with closing(connect()) as database:
        asked = _task(database, trigger="chat", source="chat")

        run = run_kind.of(database, asked, decided_card=False)

    assert run.started_by == "user_request" and not run.atlas_own
    assert run.users_words and run.in_chat and not run.in_compose


def test_a_call_outside_any_task_reads_only_its_decided_card() -> None:
    with closing(connect()) as database:
        run = run_kind.of(database, None, decided_card=True)

    assert run == run_kind.Run(decided_card=True)
    assert run.started_by is None and not run.in_chat and not run.subagent


def test_a_context_given_another_task_reads_that_tasks_run() -> None:
    with closing(connect()) as database:
        asked = _task(database, trigger="compose", source="compose")
        woken = _task(database, trigger="event", source="event")
        context = ToolContext(asked.session_id, MemoryStore(), database, task=asked)
        assert context.run.in_compose

        moved = replace(context, task=woken, reviewed_card_id="card")

        assert moved.run.trigger == "event" and not moved.run.in_compose
        assert moved.run.decided_card and not context.run.decided_card


def test_each_stored_shape_of_a_task_is_one_kind() -> None:
    # (toolset, subagent type, has a parent) as the API stores them, and the kind each one is.
    stored = {
        ("chat", None, False): "chat",
        ("compose", None, False): "compose",
        ("routine", "routineRun", False): "routine_run",
        ("proactive", "openItemCheck", False): "open_item_check",
        ("brief", "brief", False): "brief",
        ("wake_up", None, False): "wake_up",
        ("connection_assessment", None, False): "connection_assessment",
        ("first_discovery", None, False): "first_discovery",
        ("proactive", None, False): "atlas_own",
        ("round", None, False): "round",
        ("tidy_up", None, False): "tidy_up",
        ("coordinator", None, False): "coordinator",
        ("rolodex_reading", None, False): "rolodex_reading",
        ("rolodex_check", None, False): "rolodex_check",
        ("financial", "financial", False): "financial",
        ("discussion", None, False): "discussion",
        ("brief_discussion", None, False): "brief_discussion",
        ("sign_in", None, False): "sign_in",
        ("child", None, True): "executor",
        ("child", "computerUse", True): "computerUse",
        ("child", "videoReview", True): "videoReview",
    }

    kinds = {
        shape: run_kind.kind_of(shape[0], shape[1], subagent=shape[2]).name for shape in stored
    }

    assert kinds == stored


def test_a_resumed_run_named_by_its_toolset_alone_is_still_its_kind() -> None:
    # Task recovery resumes a run with the task's toolset, not its type.
    assert run_kind.kind_of("financial").sealed
    assert run_kind.kind_of("routine").name == "routine_run"
    assert run_kind.kind_of("child").name == "executor"


def test_a_toolset_no_kind_has_is_unknown_and_has_none_of_the_properties() -> None:
    unknown = run_kind.kind_of("no_such_toolset")

    assert unknown.name == "unknown"
    assert not (unknown.sealed or unknown.own_conversation or unknown.never_asks)
    assert run_kind.kind_of(None).name == "unknown"


def test_a_subagent_of_the_users_chat_is_not_their_own_conversation() -> None:
    assert run_kind.kind_of("chat").own_conversation
    assert not run_kind.kind_of("chat", subagent=True).own_conversation


def test_kinds_that_share_a_toolset_agree_on_what_its_offering_reads() -> None:
    # The offered toolsets are keyed by toolset, so these hold for every kind of one toolset.
    for kind in run_kind.KINDS:
        alike = run_kind.kind_of(kind.toolset)
        assert (kind.sealed, kind.own_conversation, kind.never_asks, kind.drives_the_screen) == (
            alike.sealed,
            alike.own_conversation,
            alike.never_asks,
            alike.drives_the_screen,
        ), kind.name


def test_a_runs_kind_is_its_tasks() -> None:
    with closing(connect()) as database:
        chat = _task(database, trigger="chat", source="chat")
        helper = _task(
            database, trigger="job", source="job", parent=chat, subagent_type="knowledgeWork"
        )

        assert run_kind.of(database, chat, decided_card=False).kind.name == "chat"
        assert run_kind.of(database, helper, decided_card=False).kind.name == "knowledgeWork"
        assert run_kind.of(database, None, decided_card=False).kind.name == "unknown"
