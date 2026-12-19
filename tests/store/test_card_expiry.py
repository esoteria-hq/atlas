"""Every card Atlas brings ends on time: at the earlier of its Open item's deadline and the end
of the user's working day."""

import json
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime

import pytest

from atlas import config, paths
from atlas.store import (
    card_dismissals,
    card_expiry,
    card_liveness,
    card_moments,
    execution_attention,
    execution_cards,
    open_item_notes,
    open_items,
    stuck_cards,
    task_states,
    tasks,
    working_day,
)
from atlas.store.db import connect
from atlas.store.waits import Wait
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC).timestamp()
NEXT_END = datetime(2026, 10, 11, 0, 0, tzinfo=UTC).timestamp()
HOUR = 3600.0
DAY = 86400.0
KINDS = {"answer": "question", "approval": "ready to approve", "blocked": "stuck"}
UNANSWERED = {
    "answer": "This question went unanswered",
    "approval": "This ready-to-approve card went unanswered",
    "blocked": "This stuck card went unanswered",
}


@pytest.fixture(autouse=True)
def in_new_york() -> None:
    config.save_rep_timezone("America/New_York")


def waiting_card(waits_on: str, at: float = AT) -> tuple[str, str]:
    task = work("chat", "Atlas asked", datetime.fromtimestamp(at, UTC))
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "kush",
                "text": "Kush's intro call",
                "done_when": "A call time is confirmed",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence="Kush's email.",
            task_id="",
            now=at,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id) VALUES(?,NULL,'Reply to Kush?',?,'event',"
            "'o',1,?,?)",
            (task.id, at, at, item.id),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (waits_on, task.id)
        )
        asked(database, task.id, "call-1", "Reply to Kush?")
        open_item_notes.asked(database, item.id, "call-1", "Reply to Kush?", at)
        database.commit()
    return task.id, item.id


def asked(database: sqlite3.Connection, task_id: str, call: str, question: str) -> None:
    arguments = json.dumps({"questions": [{"question": question, "options": ["Yes", "No"]}]})
    database.execute(
        "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
        "VALUES(?,?,'AskUserQuestion',?,'completed','{}')",
        (task_id, call, arguments),
    )


def give_deadline(database: sqlite3.Connection, item_id: str, deadline: float) -> None:
    item = open_items.get(database, item_id)
    assert item is not None
    open_items.change(
        database,
        item_id,
        item.revision,
        {"deadline": deadline},
        evidence="The call must be booked by then.",
        task_id="",
        now=AT,
    )


@pytest.mark.parametrize("waits_on", ["answer", "blocked"])
def test_a_card_waiting_on_the_user_ends_at_the_end_of_their_working_day(waits_on: str) -> None:
    card, item = waiting_card(waits_on)
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], END)
        card_expiry.expire_due(database, END - 60)
        assert not execution_attention.find(database, card).dismissed
        card_expiry.expire_due(database, END + 60)
        assert execution_attention.find(database, card).dismissed
        dismissal = card_dismissals.find(database, card)
        assert dismissal is not None and dismissal.withdrawn_reason is not None
        assert dismissal.withdrawn_reason.startswith(UNANSWERED[waits_on])
        found = open_items.get(database, item)
        assert found is not None and found.status == "open"


def test_a_ready_to_approve_card_survives_day_end_and_ends_after_72_hours() -> None:
    card, item = waiting_card("approval")
    approval_end = AT + 72 * HOUR
    with closing(connect()) as database:
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("ready to approve", approval_end)
        assert expiry is not None and expiry.why == card_expiry.APPROVAL_WINDOW
        card_expiry.expire_due(database, END + 60)
        assert not execution_attention.find(database, card).dismissed
        card_expiry.expire_due(database, approval_end - 60)
        assert not execution_attention.find(database, card).dismissed
        card_expiry.expire_due(database, approval_end + 60)
        assert execution_attention.find(database, card).dismissed
        dismissal = card_dismissals.find(database, card)
        assert dismissal is not None and dismissal.withdrawn_reason is not None
        assert dismissal.withdrawn_reason.startswith(UNANSWERED["approval"])
        found = open_items.get(database, item)
        assert found is not None and found.status == "open"


def test_a_ready_to_approve_card_honors_a_moment_past_day_end_within_72_hours() -> None:
    card, _ = waiting_card("approval")
    tomorrow = END + 10 * HOUR
    with closing(connect()) as database:
        card_moments.keep(database, card, tomorrow, "before tomorrow's board call")
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("ready to approve", tomorrow)
        assert expiry is not None and expiry.why == "before tomorrow's board call"
        card_expiry.expire_due(database, END + 60)
        assert not execution_attention.find(database, card).dismissed
        card_expiry.expire_due(database, tomorrow + 60)
        assert execution_attention.find(database, card).dismissed


def test_a_ready_to_approve_card_caps_a_far_deadline_at_72_hours() -> None:
    card, item = waiting_card("approval")
    with closing(connect()) as database:
        give_deadline(database, item, AT + 5 * DAY)
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("ready to approve", AT + 72 * HOUR)
        assert expiry is not None and expiry.why == card_expiry.APPROVAL_WINDOW


@pytest.mark.parametrize("waits_on", ["answer", "approval", "blocked"])
def test_a_card_ends_at_its_items_deadline_when_that_comes_first(waits_on: str) -> None:
    card, item = waiting_card(waits_on)
    with closing(connect()) as database:
        give_deadline(database, item, AT + 2 * HOUR)
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], AT + 2 * HOUR)
        card_expiry.expire_due(database, AT + 2 * HOUR + 60)
        assert execution_attention.find(database, card).dismissed


def test_a_deadline_after_the_working_day_leaves_the_end_of_the_day() -> None:
    card, item = waiting_card("answer")
    with closing(connect()) as database:
        give_deadline(database, item, AT + 3 * DAY)
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", END)


def test_a_deadline_already_past_when_the_card_came_leaves_the_end_of_the_day() -> None:
    card, item = waiting_card("blocked")
    with closing(connect()) as database:
        give_deadline(database, item, AT - HOUR)
        assert card_expiry.of(database, card) == card_expiry.Expiry("stuck", END)


@pytest.mark.parametrize("waits_on", ["answer", "blocked"])
def test_a_card_that_came_after_the_working_day_lasts_until_the_next_days_end(
    waits_on: str,
) -> None:
    evening = datetime(2026, 10, 10, 1, 0, tzinfo=UTC).timestamp()
    card, _ = waiting_card(waits_on, evening)
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], NEXT_END)
        card_expiry.expire_due(database, NEXT_END - 60)
        assert not execution_attention.find(database, card).dismissed


@pytest.mark.parametrize("waits_on", ["answer", "blocked"])
def test_a_card_that_came_late_in_the_working_day_lasts_until_the_next_days_end(
    waits_on: str,
) -> None:
    late = END - 7 * 60
    card, _ = waiting_card(waits_on, late)
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], NEXT_END)
        card_expiry.expire_due(database, END + 60)
        assert not execution_attention.find(database, card).dismissed


def test_a_card_that_came_with_enough_of_the_day_left_still_ends_with_it() -> None:
    card, _ = waiting_card("blocked", END - working_day.LEAST_IN_VIEW - 60)
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry("stuck", END)


def test_a_card_shown_exactly_at_the_end_of_the_day_lasts_until_the_next() -> None:
    card, _ = waiting_card("answer", END)
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", NEXT_END)


def test_the_working_day_ends_at_the_hour_the_rounds_use() -> None:
    paths.config_file().write_text(
        paths.config_file().read_text() + "proactivity:\n  rounds:\n    day_end_hour: 24\n"
    )
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", END + 4 * HOUR)


def test_with_no_time_zone_saved_a_card_lasts_a_whole_day() -> None:
    paths.config_file().write_text("")
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", AT + DAY)


def test_a_result_fades_off_home_at_the_end_of_the_day() -> None:
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='completed',wait_reason=NULL WHERE id=?", (card,))
        assert card_expiry.of(database, card) == card_expiry.Expiry("result", END)
        assert card_expiry.expire_due(database, END + 60) == []
        assert not execution_attention.find(database, card).dismissed


def decisions_asked(item: str) -> str:
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    return next(line for line in block.splitlines() if line.startswith("- Decisions asked: "))


def test_an_expired_question_is_marked_not_responded_on_its_item() -> None:
    _, item = waiting_card("answer")
    with closing(connect()) as database:
        card_expiry.expire_due(database, END + 60)
    assert decisions_asked(item).endswith(
        '"Reply to Kush?" (09 Oct) (not responded: question, asked 09 Oct 11:00, went unanswered '
        "09 Oct 20:00)"
    )


def test_expiry_leaves_an_answered_question_answered() -> None:
    card, item = waiting_card("answer")
    with closing(connect()) as database:
        open_item_notes.answered(database, card, "call-1", "Yes, Tuesday")
        asked(database, card, "call-2", "Offer Wednesday too?")
        open_item_notes.asked(database, item, "call-2", "Offer Wednesday too?", AT + DAY)
        card_expiry.expire_due(database, END + 60)
    assert decisions_asked(item) == (
        '- Decisions asked: "Reply to Kush?" (09 Oct) (answered: Yes, Tuesday); '
        '"Offer Wednesday too?" (10 Oct) (not responded: question, asked 10 Oct 11:00, went '
        "unanswered 09 Oct 20:00)"
    )


def test_an_expired_question_stops_its_work() -> None:
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        card_expiry.expire_due(database, END + 60)
        work = tasks.find(database, card)
        assert work is not None and work.status == "stopped"


def test_withdrawing_a_card_no_longer_kept_takes_nothing_off_and_stops_nothing() -> None:
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        database.execute("DELETE FROM execution_cards WHERE task_id=?", (card,))

        assert execution_attention.withdraw(database, card, END, "Its Open item closed.") is None
        work = tasks.find(database, card)
        assert work is not None and work.status == "waiting"


def deleted_as_withdrawing_begins(
    monkeypatch: pytest.MonkeyPatch, database: sqlite3.Connection, card: str
) -> None:
    """Another writer deletes the card just as withdrawing it takes the write lock."""
    real = execution_attention.transaction
    entered: list[bool] = []

    @contextmanager
    def deleting_first(connection: sqlite3.Connection) -> Generator[None]:
        if not entered:
            entered.append(True)
            database.execute("DELETE FROM execution_cards WHERE task_id=?", (card,))
        with real(connection):
            yield

    monkeypatch.setattr(execution_attention, "transaction", deleting_first)


def test_a_card_deleted_as_it_is_withdrawn_is_left_as_it_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        deleted_as_withdrawing_begins(monkeypatch, database, card)

        assert execution_attention.withdraw(database, card, END, "Its Open item closed.") is None
        work = tasks.find(database, card)
        assert work is not None and work.status == "waiting"


def test_expiry_leaves_the_follow_and_item_of_a_card_deleted_as_it_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    card, item = waiting_card("answer")
    with closing(connect()) as database:
        database.execute(
            "UPDATE execution_cards SET origin_kind='follow',origin_id='kush' WHERE task_id=?",
            (card,),
        )
        database.execute("INSERT INTO stopped_checks(key,stopped_at) VALUES('kush',?)", (AT,))
        database.commit()
        deleted_as_withdrawing_begins(monkeypatch, database, card)

        assert card_expiry.expire_due(database, END + 60) == []
        assert database.execute("SELECT key FROM stopped_checks").fetchall() == [("kush",)]
        assert database.execute(
            "SELECT not_responded FROM open_item_notes WHERE item_id=?", (item,)
        ).fetchall() == [(0,)]


@pytest.mark.parametrize("waits_on", ["answer", "approval", "blocked"])
def test_bring_back_on_an_expired_card_runs_its_items_check_now(waits_on: str) -> None:
    card, item = waiting_card(waits_on)
    ended = AT + 72 * HOUR if waits_on == "approval" else END
    with closing(connect()) as database:
        card_expiry.expire_due(database, ended + 60)
        execution_attention.bring_back(database, card, ended + DAY)
        found = execution_cards.find(database, card)
        assert found is not None and not found.visible
        due = open_items.get(database, item)
        assert due is not None and due.check_at == ended + DAY
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    assert '(The user brought back "Reply to Kush?".)' in block


def test_bring_back_on_a_stopped_card_its_watch_marked_stuck_again_brings_the_card_back() -> None:
    card, _ = waiting_card("blocked")
    with closing(connect()) as database:
        card_expiry.expire_due(database, END + 60)
        stuck_cards.mark(database, card, "Atlas can't reach Gmail.", fix="try_again", now=END + 120)

        assert execution_attention.bring_back(database, card, END + DAY).kind == "card"
        found = execution_cards.find(database, card)
        assert found is not None and found.visible


def test_bring_back_says_why_when_its_item_is_no_longer_followed() -> None:
    card, item = waiting_card("answer")
    with closing(connect()) as database:
        card_expiry.expire_due(database, END + 60)
        database.execute("UPDATE open_items SET monitoring='paused' WHERE id=?", (item,))
        with pytest.raises(ValueError, match="resume it first"):
            execution_attention.bring_back(database, card, END + DAY)


def test_a_stuck_card_ends_at_the_end_of_the_day_and_the_same_block_raises_a_fresh_one() -> None:
    with closing(connect()) as database:
        first = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=AT,
        )
        assert card_expiry.of(database, first) == card_expiry.Expiry("stuck", END)
        card_expiry.expire_due(database, END + 60)
        assert execution_attention.find(database, first).dismissed
        assert stuck_cards.find(database, first) is None

        again = stuck_cards.raise_card(
            database,
            key="offer:1",
            title="Atlas couldn't follow the offer",
            reason="The thread can't be read.",
            now=END + 9 * HOUR,
        )
        assert again != first
        shown = execution_cards.find(database, again)
        assert shown is not None and shown.visible
        assert stuck_cards.find(database, again) is not None
        assert card_expiry.of(database, again) == card_expiry.Expiry("stuck", NEXT_END)


def test_a_stuck_card_raised_again_the_same_day_stays_one_card() -> None:
    with closing(connect()) as database:
        first = stuck_cards.raise_card(
            database, key="offer:1", title="Offer", reason="The thread can't be read.", now=AT
        )
        again = stuck_cards.raise_card(
            database, key="offer:1", title="Offer", reason="Still can't be read.", now=AT + HOUR
        )
        assert again == first


def test_a_card_set_aside_until_morning_isnt_withdrawn_and_comes_back_for_that_day() -> None:
    card, _ = waiting_card("answer")
    morning = datetime(2026, 10, 10, 12, 0, tzinfo=UTC).timestamp()
    with closing(connect()) as database:
        execution_attention.not_now(database, card, morning)
        card_expiry.expire_due(database, END + 60)
        assert not execution_attention.find(database, card).dismissed
        execution_attention.wake(database, morning)
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", NEXT_END)
        card_expiry.expire_due(database, morning + 60)
        assert not execution_attention.find(database, card).dismissed


@pytest.mark.parametrize("relationship", ["followup", "helper"])
@pytest.mark.parametrize("waits_on", ["answer", "approval"])
def test_expiry_stops_waiting_work_anywhere_on_the_card(relationship: str, waits_on: str) -> None:
    card, _ = waiting_card(waits_on)
    waiting = work("chat", "Later decision", datetime.fromtimestamp(AT, UTC))
    expected_end = AT + 72 * HOUR if waits_on == "approval" else END
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='completed',wait_reason=NULL WHERE id=?", (card,))
        if relationship == "followup":
            database.execute("INSERT INTO execution_followups VALUES(?,?)", (waiting.id, card))
        else:
            database.execute("UPDATE tasks SET parent_id=? WHERE id=?", (card, waiting.id))
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (waits_on, waiting.id)
        )
        asked(database, waiting.id, "later-call", "Offer Wednesday too?")
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], expected_end)
        card_expiry.expire_due(database, expected_end + 60)
        assert execution_attention.find(database, card).dismissed
        stopped = tasks.find(database, waiting.id)
        assert stopped is not None and stopped.status == "stopped"


@pytest.mark.parametrize("waits_on", ["answer", "approval"])
def test_a_new_decision_on_an_old_card_lasts_until_its_own_window(waits_on: Wait) -> None:
    card, item = waiting_card("blocked")
    with closing(connect()) as database:
        later = END + 9 * HOUR
        expected_end = later + 72 * HOUR if waits_on == "approval" else NEXT_END
        task_states.wait_on_the_rep(database, card, waits_on, now=later)
        asked(database, card, "new-call", "Offer Wednesday too?")
        open_item_notes.asked(database, item, "new-call", "Offer Wednesday too?", later)
        card_expiry.expire_due(database, later + 60)
        assert not execution_attention.find(database, card).dismissed
        assert card_expiry.of(database, card) == card_expiry.Expiry(KINDS[waits_on], expected_end)
        card_expiry.expire_due(database, expected_end + 60)
        assert execution_attention.find(database, card).dismissed


def test_mixed_waits_end_at_the_first_due_one() -> None:
    card, item_id = waiting_card("approval")
    helper = work("chat", "Later question", datetime.fromtimestamp(AT + HOUR, UTC))
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET parent_id=? WHERE id=?", (card, helper.id))
        task_states.wait_on_the_rep(database, helper.id, "answer", now=END + HOUR)
        asked(database, helper.id, "helper-question", "Offer Wednesday too?")
        assert card_expiry.of(database, card) == card_expiry.Expiry("question", NEXT_END)
        give_deadline(database, item_id, AT + HOUR)
        assert card_expiry.of(database, card) == card_expiry.Expiry("ready to approve", AT + HOUR)


def test_a_card_ends_at_its_own_moment_when_that_comes_first() -> None:
    card, item = waiting_card("answer")
    with closing(connect()) as database:
        card_moments.keep(database, card, AT + HOUR, "before Kush's noon call")
        give_deadline(database, item, AT + 2 * HOUR)
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("question", AT + HOUR)
        assert expiry is not None and expiry.why == "before Kush's noon call"
        card_expiry.expire_due(database, AT + HOUR - 60)
        assert not execution_attention.find(database, card).dismissed
        card_expiry.expire_due(database, AT + HOUR + 60)
        assert execution_attention.find(database, card).dismissed


def test_a_moment_after_the_items_deadline_leaves_the_deadline() -> None:
    card, item = waiting_card("approval")
    with closing(connect()) as database:
        card_moments.keep(database, card, AT + 3 * HOUR, "before the 2 pm send")
        give_deadline(database, item, AT + 2 * HOUR)
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("ready to approve", AT + 2 * HOUR)
        assert expiry is not None and expiry.why == "its Open item's deadline"


def test_a_moment_after_the_end_of_the_day_is_cut_back_to_it() -> None:
    card, _ = waiting_card("blocked")
    with closing(connect()) as database:
        card_moments.keep(database, card, AT + 3 * DAY, "before Friday's renewal")
        expiry = card_expiry.of(database, card)
        assert expiry == card_expiry.Expiry("stuck", END)
        assert expiry is not None and expiry.why == "the end of the user's working day"


def test_a_result_fades_at_its_own_moment() -> None:
    card, _ = waiting_card("answer")
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='completed',wait_reason=NULL WHERE id=?", (card,))
        card_moments.keep(database, card, AT + HOUR, "prep for the noon call")
        assert card_expiry.of(database, card) == card_expiry.Expiry("result", AT + HOUR)
        found = execution_cards.find(database, card)
        assert found is not None
        day = working_day.current()
        assert not card_liveness.faded(
            database, found, needs_you=False, status="completed", now=AT + HOUR - 60, day=day
        )
        assert card_liveness.faded(
            database, found, needs_you=False, status="completed", now=AT + HOUR, day=day
        )
