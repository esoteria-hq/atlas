"""A long tool result reaches the model as its start and end within SOURCE_BYTES, the whole saved
where the header says, and the header's offset reads on from where the start stops."""

import re
import sqlite3
import uuid

import pytest

from atlas.store import saved_results, sessions, task_sources, tasks


def _task(database: sqlite3.Connection) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt", now=1)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=1)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Read the customer's mail",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=1,
    )


def _read_on(task: tasks.Task, sent: str) -> tuple[str, list[str], int]:
    found = re.search(r"(saved/([a-z0-9-]+)\.txt).*?Read with offset (\d+)", sent)
    assert found is not None, sent[:400]
    lines = list(saved_results.lines(task.session_id, found[2]))
    start = sent.split("\n", 1)[1].split("\n[Middle left out", 1)[0]
    return start, lines, int(found[3])


def test_a_multibyte_result_over_the_limit_is_sent_once_within_it(
    database: sqlite3.Connection,
) -> None:
    text = "\n".join(
        f"[{n}] お客様からのメールの本文です。来週の打ち合わせの件でご連絡します。"
        for n in range(500)
    )
    assert len(text.encode()) > 45_000 and len(text) < 20_000
    task = _task(database)

    sent = task_sources.bounded(database, task, "tool result mail", text, now=2)

    assert len(sent.encode()) <= task_sources.SOURCE_BYTES
    start, lines, offset = _read_on(task, sent)
    end = sent.split("\n[Middle left out", 1)[1].split("]\n", 1)[1]
    assert lines[offset - 1] not in start
    assert lines[offset - 1] not in end, "the end repeats what the offset reads on from"
    assert not set(start.split("\n")) & set(end.split("\n")), "the end repeats the start"
    assert f"{len(text):,} characters" in sent


def test_the_headers_offset_reads_on_from_where_the_start_stops(
    database: sqlite3.Connection,
) -> None:
    text = "\n".join(f"[{n}] Sync with the Acme team about the rollout plan." for n in range(2_000))
    task = _task(database)

    sent = task_sources.bounded(database, task, "tool result listing", text, now=2)

    start, lines, offset = _read_on(task, sent)
    assert start.endswith(lines[offset - 2]), "the start stops mid-line"
    assert start.split("\n")[-1] == lines[offset - 2]
    assert lines[offset - 1] not in start


def test_retained_fallback_respects_can_read(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _refuse(*_args: object, **_kwargs: object) -> object:
        raise OSError("disk full")

    monkeypatch.setattr(saved_results, "save", _refuse)
    text = "x" * (task_sources.SOURCE_BYTES + 2_000)
    task = _task(database)

    readable = task_sources.bounded_with(
        task_sources.TaskSource(database, task, "disk-ok", 2),
        text,
        budget=task_sources.SpillBudget(can_read=True),
    )
    unreadable = task_sources.bounded_with(
        task_sources.TaskSource(database, task, "disk-unreadable", 2),
        text,
        budget=task_sources.SpillBudget(can_read=False, can_search=False),
    )

    assert "Read with path saved/" in readable
    assert "Read" not in unreadable and "read it from" not in unreadable
    assert "\n[Middle left out]\n" in unreadable
