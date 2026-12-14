"""A run that reuses a session is told again when the user's bar or LESSONS.md changed since the
session last heard it."""

import uuid
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from atlas import bringing
from atlas.harness.lessons_note import (
    BAR,
    CHAT_BALANCED,
    CHAT_BAR,
    HEADING,
    READING,
    chat_report_bar,
    lessons_note,
)
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence, Remove
from atlas.source_evidence import ContextNote
from atlas.store import run_kind, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredNote
from tests.store import cards_log_records as records

TODAY = records.AT.date()
LESSON = "The user leaves CI failure mail from GitHub alone."


def _wake_up() -> str:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="job", model="gpt", now=records.NOW)
        message = sessions.add_message(database, session, Message("user", "Go"), now=records.NOW)
        return tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Go",
            trigger="event",
            toolset="wake_up",
            owner="atlas",
            now=records.NOW,
        ).id


def _note(task_id: str, history: list[Message], *, reporting: bool = False) -> tuple[str, str]:
    with closing(connect()) as database:
        task = tasks.find(database, task_id)
        assert task is not None
        run = run_kind.of(database, task, decided_card=False)
        trusted, ref = lessons_note(database, task, run, history, TODAY)
        if not trusted and reporting:
            trusted = chat_report_bar(database, task, run)
        return trusted, ref


def _told(trusted: str, reference: str) -> Message:
    evidence = ContextNote(trusted, {}, reference).evidence_text()
    return Message("user", "Go", notes=(StoredNote(evidence=evidence, trusted=trusted),))


def test_a_session_told_the_quiet_bar_is_told_when_the_user_goes_back_to_balanced() -> None:
    bringing.save_level("quiet")
    wake_up = _wake_up()
    trusted, _ = _note(wake_up, [])
    assert BAR["quiet"] in trusted
    bringing.save_level("balanced")

    now, _ = _note(wake_up, [_told(trusted, "")])

    assert now, "the run still acting on the Quiet bar is told it no longer holds"
    assert BAR["quiet"] not in now and READING not in now
    assert "Balanced" in now
    again, _ = _note(wake_up, [_told(trusted, ""), _told(now, "")])
    assert again == "", "told once"


def test_a_session_told_lessons_is_told_when_the_file_has_none_left() -> None:
    evidence = Evidence(TODAY - timedelta(days=5), TODAY, 5, 0, 0, ())
    lessons.edit(
        [Add("bring_less", LESSON, evidence, "five seen")],
        by="review",
        now=datetime.combine(TODAY, datetime.min.time(), UTC),
        forgotten=lambda _: False,
    )
    wake_up = _wake_up()
    trusted, reference = _note(wake_up, [])
    assert LESSON in reference
    lessons.edit([Remove(LESSON)], by="page", now=records.AT, forgotten=lambda _: False)

    _, now = _note(wake_up, [_told(trusted, reference)])

    assert HEADING in now and LESSON not in now, "the run is told the lessons it heard are gone"
    _, again = _note(wake_up, [_told(trusted, reference), _told("", now)])
    assert again == "", "told once"


def test_a_session_is_told_the_lessons_when_the_last_line_goes_and_when_they_come_back() -> None:
    evidence = Evidence(TODAY - timedelta(days=5), TODAY, 5, 0, 0, ())
    how = "Pricing questions: bring them in two lines; the user reads them on a phone."
    at = datetime.combine(TODAY, datetime.min.time(), UTC)
    lessons.edit(
        [Add("bring_less", LESSON, evidence, "five"), Add("how_to_bring", how, evidence, "five")],
        by="review",
        now=at,
        forgotten=lambda _: False,
    )
    wake_up = _wake_up()
    trusted, both = _note(wake_up, [])
    lessons.edit([Remove(how)], by="page", now=records.AT, forgotten=lambda _: False)

    _, one = _note(wake_up, [_told(trusted, both)])

    assert LESSON in one and how not in one
    removed = lessons.history()[-1].id
    lessons.undo(removed, by="page", now=records.AT, forgotten=lambda _: False)
    _, back = _note(wake_up, [_told(trusted, both), _told("", one)])
    assert how in back


def test_a_run_offered_no_quiet_is_told_its_own_words_once_and_again_once_offered_quiet() -> None:
    bringing.save_level("quiet")
    wake_up = _wake_up()
    with closing(connect()) as database:
        task = tasks.find(database, wake_up)
        assert task is not None
        own = run_kind.of(database, task, decided_card=False)
        users = replace(own, started_by="user_request")
        plain, _ = lessons_note(database, task, users, [], TODAY)
        again, _ = lessons_note(database, task, users, [_told(plain, "")], TODAY)
        offered, _ = lessons_note(database, task, own, [_told(plain, "")], TODAY)

    assert "skip a marginal card" in plain and "quiet," not in plain
    assert again == "", "told once"
    assert READING in offered and BAR["quiet"] in offered, "told what quiet is once offered it"


def test_a_session_never_told_anything_hears_nothing_of_balanced_or_an_empty_file() -> None:
    trusted, reference = _note(_wake_up(), [])

    assert trusted == READING
    assert "Keep bringing" in trusted
    assert reference == ""


def _chat() -> str:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="gpt", now=records.NOW)
        message = sessions.add_message(database, session, Message("user", "Hi"), now=records.NOW)
        return tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Hi",
            trigger="chat",
            toolset="chat",
            owner="user",
            now=records.NOW,
        ).id


def test_a_users_chat_receives_the_chat_bar_for_eager_and_quiet_without_lessons() -> None:
    evidence = Evidence(TODAY - timedelta(days=5), TODAY, 5, 0, 0, ())
    lessons.edit(
        [Add("bring_less", LESSON, evidence, "five seen")],
        by="review",
        now=datetime.combine(TODAY, datetime.min.time(), UTC),
        forgotten=lambda _: False,
    )
    chat = _chat()
    assert _note(chat, []) == ("", ""), "balanced chat gets no extra note"

    bringing.save_level("eager")
    eager, ref = _note(chat, [])
    assert eager == CHAT_BAR["eager"]
    assert ref == "" and LESSON not in eager and READING not in eager
    assert _note(chat, [_told(eager, "")]) == ("", ""), "told once"

    bringing.save_level("quiet")
    quiet, ref = _note(chat, [_told(eager, "")])
    assert quiet == CHAT_BAR["quiet"] and ref == ""

    bringing.save_level("balanced")
    back, ref = _note(chat, [_told(eager, ""), _told(quiet, "")])
    assert back == CHAT_BALANCED and ref == ""
    assert _note(chat, [_told(eager, ""), _told(quiet, ""), _told(back, "")]) == ("", "")


def test_a_users_chat_resurfaces_non_balanced_chat_bar_on_subagent_report_wake() -> None:
    assert "Subagent's report" in CHAT_BAR["eager"]
    assert "even when nothing is urgent" in CHAT_BAR["eager"]
    assert "zero offers" in CHAT_BAR["eager"]

    chat = _chat()
    assert _note(chat, [], reporting=True) == ("", ""), "balanced wake stays quiet"

    bringing.save_level("eager")
    first_eager, _ = _note(chat, [])
    assert first_eager == CHAT_BAR["eager"]
    assert _note(chat, [_told(first_eager, "")]) == ("", ""), "ordinary turn does not repeat"
    assert _note(chat, [_told(first_eager, "")], reporting=True) == (
        CHAT_BAR["eager"],
        "",
    ), "subagent-report wake re-surfaces eager chat bar"
    assert _note(chat, [_told(first_eager, ""), _told(first_eager, "")]) == ("", "")

    bringing.save_level("quiet")
    first_quiet, _ = _note(chat, [_told(first_eager, "")])
    assert first_quiet == CHAT_BAR["quiet"]
    assert _note(chat, [_told(first_eager, ""), _told(first_quiet, "")]) == ("", "")
    assert _note(chat, [_told(first_eager, ""), _told(first_quiet, "")], reporting=True) == (
        CHAT_BAR["quiet"],
        "",
    ), "subagent-report wake re-surfaces quiet chat bar"

    bringing.save_level("balanced")
    back, _ = _note(chat, [_told(first_quiet, "")], reporting=True)
    assert back == CHAT_BALANCED
    assert _note(chat, [_told(first_quiet, ""), _told(back, "")], reporting=True) == ("", "")

    bringing.save_level("eager")
    wake_up = _wake_up()
    wake_first, _ = _note(wake_up, [])
    assert BAR["eager"] in wake_first and READING in wake_first
    assert _note(wake_up, [_told(wake_first, "")], reporting=True) == ("", ""), (
        "background runs never repeat their bar on reporting wakes"
    )
