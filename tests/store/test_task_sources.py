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


def _saved_name(sent: str) -> str:
    found = re.search(r"saved/([a-z0-9-]+)\.txt", sent)
    assert found is not None, sent[:400]
    return found[1]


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


def test_tool_bounds_spill_20kb_compactly_with_full_text_saved(
    database: sqlite3.Connection,
) -> None:
    text = "\n".join(f"[{n:03d}] Transcript line for quarterly review." for n in range(440))
    assert 19_000 < len(text.encode()) < 22_000
    task = _task(database)
    source = task_sources.TaskSource(database, task, "tool result transcript", 2)
    budget = task_sources.SpillBudget(
        max_bytes=task_sources.TOOL_SOURCE_BYTES,
        head_bytes=task_sources.TOOL_HEAD_BYTES,
        tail_bytes=task_sources.TOOL_TAIL_BYTES,
        can_read=True,
        can_search=True,
    )

    sent = task_sources.bounded_with(source, text, budget=budget)

    assert len(sent.encode()) <= 9_000
    start, lines, offset = _read_on(task, sent)
    assert "\n".join(lines) == text
    assert "SearchFiles finds words in it.]" in sent.splitlines()[0]
    assert lines[offset - 1] not in start


def test_reference_omits_search_hint_when_can_search_is_false(
    database: sqlite3.Connection,
) -> None:
    text = "\n".join(f"[{n:03d}] Calendar event entry for sprint planning." for n in range(440))
    task = _task(database)
    source = task_sources.TaskSource(database, task, "tool result calendar", 2)
    budget = task_sources.SpillBudget(
        max_bytes=task_sources.TOOL_SOURCE_BYTES,
        head_bytes=task_sources.TOOL_HEAD_BYTES,
        tail_bytes=task_sources.TOOL_TAIL_BYTES,
        can_read=True,
        can_search=False,
    )

    sent = task_sources.bounded_with(source, text, budget=budget)

    header = sent.splitlines()[0]
    assert "Read with offset " in header
    assert "SearchFiles" not in sent
    assert "\n".join(saved_results.lines(task.session_id, _saved_name(sent))) == text


def test_reference_omits_read_and_search_hints_when_can_read_is_false(
    database: sqlite3.Connection,
) -> None:
    text = "\n".join(f"[{n:04d}] Long payload line from a read-less job." for n in range(1_000))
    assert len(text.encode()) > task_sources.SOURCE_BYTES
    task = _task(database)
    source = task_sources.TaskSource(database, task, "tool result payload", 2)
    budget = task_sources.SpillBudget(can_read=False, can_search=False)

    sent = task_sources.bounded_with(source, text, budget=budget)

    assert sent.startswith("[Saved result: tool result payload; saved/")
    assert "Only the start and the end are below.]" in sent.splitlines()[0]
    assert "\n[Middle left out]\n" in sent
    assert "Read" not in sent and "SearchFiles" not in sent and "read it from" not in sent
    assert "\n".join(saved_results.lines(task.session_id, _saved_name(sent))) == text


def test_preview_respects_read_and_search_capabilities_when_nothing_is_shown(
    database: sqlite3.Connection,
) -> None:
    text = "line\n" * 5_000
    task = _task(database)

    full = task_sources.preview_with(
        task_sources.TaskSource(database, task, "full", 2),
        text,
        room=0,
        budget=task_sources.SpillBudget(can_read=True, can_search=True),
    )
    read_only = task_sources.preview_with(
        task_sources.TaskSource(database, task, "read-only", 2),
        text,
        room=0,
        budget=task_sources.SpillBudget(can_read=True, can_search=False),
    )
    neither = task_sources.preview_with(
        task_sources.TaskSource(database, task, "neither", 2),
        text,
        room=0,
        budget=task_sources.SpillBudget(can_read=False, can_search=False),
    )

    assert "Read reads any part and SearchFiles finds words in it.]" in full
    assert "Read reads any part.]" in read_only and "SearchFiles" not in read_only
    assert "None of it is shown here.]" in neither
    assert "Read" not in neither and "SearchFiles" not in neither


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
