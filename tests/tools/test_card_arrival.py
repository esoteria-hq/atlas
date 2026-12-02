"""A card arrives quietly only in work Atlas started itself (.scratch/proactivity-lessons/spec.md,
How Atlas reads the lessons), only when a lesson to bring less that hasn't lapsed or the user's
Quiet level gives it a reason, and never for work about a buyer, money, a deadline or something
the user asked Atlas to watch; the rows of tests/api/proactive_cases_notices_limits.py drive a
quiet card through a Wake-up."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from atlas import bringing
from atlas.harness.lessons_note import BAR, READING
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, tasks
from atlas.store.db import connect, migrate
from atlas.tools import card_arrival
from atlas.tools.ask_user_question import ask_user_question
from atlas.tools.registry import ToolContext
from atlas.tools.tool_effects import QUIET
from tests.store import cards_log_records as records
from tests.store import test_lesson_bounds as bounds
from tests.tools.test_quiet_never_hides_a_floor_card import wake_up

QUESTION = {"questions": [{"question": "Send the pilot terms?", "options": ["Yes", "No"]}]}


def test_a_question_the_user_asked_for_cant_be_quiet() -> None:
    with closing(connect()) as database:
        context = ToolContext("s-1", MemoryStore(), database)
        said = json.loads(ask_user_question({**QUESTION, "quiet": "Left alone before."}, context))

    assert "only for a card of work Atlas started itself" in said["error"]


def test_a_blank_quiet_reason_is_no_reason() -> None:
    with closing(connect()) as database:
        context = ToolContext("s-1", MemoryStore(), database)
        said = json.loads(ask_user_question({**QUESTION, "quiet": "  "}, context))

    assert "error" not in said


@pytest.fixture
def in_memory() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        migrate(connection)
        yield connection


def _atlas_own(database: sqlite3.Connection) -> ToolContext:
    session, task = wake_up(database)
    return ToolContext(
        session, MemoryStore(), database, trigger="event", task=task, clock=lambda: records.AT
    )


def _bring_less_ci_mail(checked: datetime) -> None:
    evidence = Evidence(checked.date(), checked.date(), 4, 0, 0, ())
    lessons.edit(
        [Add("bring_less", "CI failure mail from GitHub: bring it quietly.", evidence, "seen")],
        by="review",
        now=checked,
        forgotten=lambda _: False,
    )


def test_quiet_with_no_lesson_and_the_balanced_level_is_refused(
    in_memory: sqlite3.Connection,
) -> None:
    """Live 2026-11-19: with the lesson taken back and the user's Preference asking for podcast
    invitations, a Wake-up still brought one quietly, reasoning from past behaviour."""
    said = card_arrival.read({"quiet": "Left the last five alone."}, _atlas_own(in_memory))

    assert said == card_arrival.NO_REASON


def test_quiet_with_a_lesson_to_bring_less_is_taken(in_memory: sqlite3.Connection) -> None:
    _bring_less_ci_mail(records.AT)

    said = card_arrival.read({"quiet": "Left the last five alone."}, _atlas_own(in_memory))

    assert said == card_arrival.Arrival("quiet", "Left the last five alone.")


def test_quiet_at_the_users_quiet_level_is_taken(in_memory: sqlite3.Connection) -> None:
    bringing.save_level("quiet")

    said = card_arrival.read({"quiet": "A marginal invitation."}, _atlas_own(in_memory))

    assert said == card_arrival.Arrival("quiet", "A marginal invitation.")


def test_a_lapsed_bring_less_line_is_no_reason_to_be_quiet(in_memory: sqlite3.Connection) -> None:
    _bring_less_ci_mail(records.AT - timedelta(days=lessons.LAPSES_AFTER_DAYS))

    said = card_arrival.read({"quiet": "Left the last five alone."}, _atlas_own(in_memory))

    assert said == card_arrival.NO_REASON


def _read_quiet(database: sqlite3.Connection, task_id: str) -> card_arrival.Arrival | str | None:
    """What a card tool's call saying quiet gets in the Wake-up `task_id`."""
    task = tasks.find(database, task_id)
    assert task is not None
    context = ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        trigger="event",
        task=task,
        clock=lambda: records.AT,
    )
    return card_arrival.read({"quiet": "The user leaves mail like this alone."}, context)


def _refused(said: card_arrival.Arrival | str | None, why: str) -> bool:
    """Whether quiet was refused, the refusal saying the work is `why`."""
    return isinstance(said, str) and why in said and "arrives as usual" in said


def test_quiet_on_a_buyers_email_is_refused_under_a_lesson_about_another_kind() -> None:
    """A lesson never applies to a buyer, money, a deadline or something the user asked Atlas to
    watch (.scratch/proactivity-lessons/spec.md), whatever lesson the run cites."""
    _bring_less_ci_mail(records.AT)
    buyer, money, marginal = (records.wake_up(thread) for thread in ("dana-1", "inv-1", "pod-1"))
    bounds.scored(buyer, {"buyer": 0.9, "money": 0.1})
    bounds.scored(money, {"buyer": 0.1, "money": bounds.SURE})
    bounds.scored(marginal, {"buyer": 0.3, "money": 0.2, "asked_to_watch": 0.1})

    with closing(connect()) as database:
        said = {task: _read_quiet(database, task) for task in (buyer, money, marginal)}

    assert _refused(said[buyer], "a buyer's")
    assert _refused(said[money], "about money")
    assert said[marginal] == card_arrival.Arrival("quiet", "The user leaves mail like this alone.")


def test_quiet_at_the_quiet_level_on_an_item_with_a_deadline_or_one_watched_is_refused() -> None:
    """The Quiet level still rings for what clearly needs the user."""
    bringing.save_level("quiet")
    due, watched = records.wake_up("due-1"), records.wake_up("watch-1")
    bounds.on_item(due, by=due, deadline=records.NOW + records.DAY)
    with closing(connect()) as database:
        chat_task = action_reviews.task_for(database, records.users_chat())
    assert chat_task is not None
    bounds.on_item(watched, by=chat_task.id)

    with closing(connect()) as database:
        said = {task: _read_quiet(database, task) for task in (due, watched)}

    assert _refused(said[due], "a deadline")
    assert _refused(said[watched], "something the user asked Atlas to watch")


def test_the_words_quiet_rests_on_ring_for_any_deadline_as_its_refusal_does() -> None:
    """Quiet is refused on an Open item with any deadline (`lesson_bounds`), a week out as much as
    today, so the words a run reads on when a card may come quietly say so, never "a deadline
    within a day" (the Quiet level) or "a deadline today" (the reading, the quiet field)."""
    bringing.save_level("quiet")
    due = records.wake_up("due-1")
    bounds.on_item(due, by=due, deadline=records.NOW + 7 * records.DAY)
    with closing(connect()) as database:
        said = _read_quiet(database, due)

    assert _refused(said, "on an Open item with a deadline")
    for words in (BAR["quiet"], READING, QUIET["description"]):
        assert "a deadline within a day" not in words and "a deadline today" not in words, words
        assert "an Open item with a deadline" in words, words
