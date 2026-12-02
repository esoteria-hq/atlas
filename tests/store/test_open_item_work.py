"""An Open item points to the runs that worked on it (.scratch/acts-ahead/issues/03-an-item-
points-to-the-work-done-on-it.md): its block's Work so far line, code's own, names the newest
three by session with their kind, when they started, how they ended and what they left, says
how many older it left out, leaves out the run reading it, and survives a block copied back."""

import hashlib
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import config, paths
from atlas.store import (
    approvals,
    open_items,
    open_items_file,
    published_files,
    runs,
    saved_drafts,
    tasks,
)
from atlas.store.db import connect
from atlas.store.sessions import Message, Source, add_message, create_session
from atlas.store.usage import Usage

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=UTC).timestamp()
MINUTE = 60.0
ITEM = {
    "goal_key": "northwind-pilot-handoff",
    "text": "Northwind pilot handoff",
    "done_when": "Dana confirms the handoff date.",
    "waiting_on": "them",
    "people": ["Dana"],
    "check_at": NOW + 86400,
    "check_reason": "Dana said she'd confirm by tomorrow",
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    config.save_rep_timezone("UTC")
    with closing(connect()) as connection:
        yield connection


def a_run(
    database: sqlite3.Connection,
    at: float,
    *,
    source: Source = "event",
    toolset: str = "wake_up",
    subagent_type: str | None = None,
) -> tasks.Task:
    """A root task of its own session, begun at `at`, still running."""
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source=source, model="gpt-6-luna", now=at)
    message = add_message(database, session_id, Message("user", "Dana wrote again"), now=at)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="Look into Dana's email",
        trigger=source,
        toolset=toolset,
        owner="test",
        now=at,
        subagent_type=subagent_type,
    )


def ended(database: sqlite3.Connection, task: tasks.Task, outcome: str, status: str) -> None:
    """The task's one run ended, its outcome decided as `run_outcomes` decides it."""
    run = runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=task.created_at,
    )
    runs.end(database, run.id, ending="answered", detail=None, usage=Usage(), now=task.created_at)
    runs.concluded(database, run.id, outcome, "")
    database.execute("UPDATE tasks SET status=? WHERE id=?", (status, task.id))
    database.commit()


def opened(database: sqlite3.Connection, by: tasks.Task) -> open_items.Item:
    return open_items.add(database, dict(ITEM), evidence="Dana's email.", task_id=by.id, now=NOW)


def written_by(database: sqlite3.Connection, item: open_items.Item, task: tasks.Task) -> None:
    current = open_items.get(database, item.id)
    assert current is not None
    open_items.change(
        database,
        item.id,
        current.revision,
        {"notes": f"Looked again at {task.created_at:.0f}."},
        evidence="Dana's email.",
        task_id=task.id,
        now=task.created_at,
    )


def block(database: sqlite3.Connection, item: open_items.Item, reader: str | None = None) -> str:
    found = open_items_file.block_of(database, item.id, now=NOW + 3600, reader=reader)
    assert found is not None
    return found


def work_so_far(text: str) -> str:
    [line] = [line for line in text.splitlines() if line.startswith("- Work so far:")]
    return line


def test_an_item_no_run_worked_on_has_no_work_so_far(database: sqlite3.Connection) -> None:
    item = open_items.add(database, dict(ITEM), evidence="Dana's email.", task_id="", now=NOW)

    assert "- Work so far: none" in block(database, item).splitlines()
    assert "- Work so far: none" in paths.open_items_file().read_text().splitlines()


def test_two_runs_one_ending_quietly_are_listed_newest_first_with_how_each_ended(
    database: sqlite3.Connection,
) -> None:
    first = a_run(database, NOW)
    item = opened(database, first)
    ended(database, first, "quiet", "completed")
    second = a_run(database, NOW + 10 * MINUTE)
    written_by(database, item, second)
    ended(database, second, "card shown", "completed")

    assert work_so_far(block(database, item)) == (
        f"- Work so far: Wake-up 2026-11-14 09:10, card shown (session {second.session_id}); "
        f"Wake-up 2026-11-14 09:00, finished quietly (session {first.session_id})"
    )


def test_the_newest_three_are_listed_and_the_older_ones_counted(
    database: sqlite3.Connection,
) -> None:
    first = a_run(database, NOW)
    item = opened(database, first)
    later = [a_run(database, NOW + n * MINUTE) for n in range(1, 5)]
    for each in later:
        written_by(database, item, each)

    line = work_so_far(block(database, item))

    sessions = [each.session_id for each in reversed(later[1:])]
    assert [part.split("(session ")[1].rstrip(")") for part in line.split("; ")[:3]] == sessions
    assert line.endswith("; 2 older left out")
    assert first.session_id not in line and later[0].session_id not in line


def test_a_chat_whose_two_turns_wrote_the_item_is_named_once_by_its_session(
    database: sqlite3.Connection,
) -> None:
    turn = a_run(database, NOW, source="chat", toolset="chat")
    item = opened(database, turn)
    message = add_message(database, turn.session_id, Message("user", "And Dana?"), now=NOW + 60)
    again = tasks.begin(
        database,
        session_id=turn.session_id,
        message_id=message,
        instruction="And Dana?",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW + MINUTE,
    )
    written_by(database, item, again)

    assert work_so_far(block(database, item)) == (
        f"- Work so far: chat 2026-11-14 09:01, still working (session {turn.session_id})"
    )


def test_the_run_reading_the_item_is_not_its_own_earlier_work(
    database: sqlite3.Connection,
) -> None:
    first = a_run(database, NOW)
    item = opened(database, first)
    ended(database, first, "quiet", "completed")
    reading = a_run(database, NOW + MINUTE)
    written_by(database, item, reading)
    helper = tasks.begin(
        database,
        session_id=reading.session_id,
        message_id=reading.message_id,
        instruction="Read Dana's thread",
        trigger="job",
        toolset="child",
        owner="test",
        now=NOW + 2 * MINUTE,
        parent_id=reading.id,
    )

    for reader in (reading.id, helper.id):
        line = work_so_far(block(database, item, reader=reader))
        assert reading.session_id not in line and first.session_id in line
    assert reading.session_id in work_so_far(block(database, item))


def test_each_run_says_what_kind_it_was_how_it_stands_and_what_it_left(
    database: sqlite3.Connection,
) -> None:
    first = a_run(database, NOW)
    item = opened(database, first)
    content = b"# Northwind handoff plan"
    published_files.publish(
        database,
        task_id=first.id,
        session_id=first.session_id,
        name="handoff-plan.md",
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=NOW,
    )
    for subject in ("Handoff date", "Pilot scope"):
        saved_drafts.keep(
            database,
            session_id=first.session_id,
            account="me@example.com",
            recipients=["dana@northwind.io"],
            subject=subject,
            now=NOW,
        )
    ended(database, first, "quiet", "completed")
    check = a_run(
        database, NOW + MINUTE, source="job", toolset="proactive", subagent_type="openItemCheck"
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
        "open_item_id) VALUES(?,NULL,'Northwind pilot handoff',?,'event',?)",
        (check.id, NOW + MINUTE, item.id),
    )
    drafting = a_run(database, NOW + 2 * MINUTE)
    written_by(database, item, drafting)
    approvals.create_card(
        database,
        session_id=drafting.session_id,
        tool_call_id="draft-1",
        connection_id="google-1",
        account="me@example.com",
        kind="email.send",
        payload={"to": ["dana@northwind.io"], "subject": "Handoff", "body": "Hi Dana,"},
        summary="Email to dana@northwind.io: Handoff",
        now=NOW + 2 * MINUTE,
    )
    database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (drafting.id,))
    database.commit()

    entries = work_so_far(block(database, item)).removeprefix("- Work so far: ").split("; ")

    assert entries == [
        f"Wake-up 2026-11-14 09:02, draft waiting (session {drafting.session_id})",
        f"check 2026-11-14 09:01, still working (session {check.session_id})",
        "Wake-up 2026-11-14 09:00, finished quietly, left 1 file and 2 mailbox drafts "
        f"(session {first.session_id})",
    ]


def test_a_copied_block_parses_back_and_the_line_stays_codes(
    database: sqlite3.Connection,
) -> None:
    first = a_run(database, NOW)
    item = opened(database, first)
    ended(database, first, "quiet", "completed")
    written = block(database, item)
    line = work_so_far(written)
    without = "\n".join(each for each in written.splitlines() if each != line)

    copied = open_items_file.parse(written, now=NOW)
    edited = open_items_file.parse(
        written.replace(line, "- Work so far: none, start over"), now=NOW
    )

    assert copied == open_items_file.parse(without, now=NOW) == edited
    assert "Work so far" not in copied.values["notes"]
    open_items.change(
        database,
        item.id,
        item.revision,
        {**edited.values, "notes": "Dana is out until Monday."},
        evidence="A copied block, its Work so far line edited.",
        task_id="",
        now=NOW + MINUTE,
    )
    assert work_so_far(block(database, item)) == line
