"""One answer to "is this Atlas card live?" (`store.card_liveness`), read the same by every
reader of a card's standing."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import config
from atlas.api import tidy_up
from atlas.store import (
    card_dismissals,
    card_moments,
    card_seen,
    execution_attention,
    execution_cards,
    missed_runs,
    open_item_cards,
    open_items,
    open_items_file,
    routines,
)
from atlas.store.db import connect
from tests.api.document_records import routine, work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC).timestamp()
MORNING = datetime(2026, 10, 10, 12, 0, tzinfo=UTC).timestamp()
HOUR = 3600.0


@pytest.fixture(autouse=True)
def in_new_york() -> None:
    config.save_rep_timezone("America/New_York")


def a_card(status: str, wait: str | None = None) -> tuple[str, str]:
    task = work("event", "Atlas looked", datetime.fromtimestamp(AT, UTC))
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
            now=AT,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication) VALUES(?,NULL,'Kush replied',"
            "?,'event','o',1,?,?,'Kush can do Tuesday.')",
            (task.id, AT, AT, item.id),
        )
        database.execute(
            "UPDATE tasks SET status=?,wait_reason=? WHERE id=?", (status, wait, task.id)
        )
        database.commit()
    return task.id, item.id


def test_the_tidy_up_doesnt_see_a_finding_that_faded_at_its_own_moment() -> None:
    card, _ = a_card("completed")
    with closing(connect()) as database:
        card_moments.keep(database, card, AT + HOUR, "before the noon call")
        database.commit()
        assert [each.task_id for each in tidy_up.on_home(database, AT + HOUR - 60)] == [card]
        assert tidy_up.on_home(database, AT + 2 * HOUR) == []


def test_a_card_set_aside_leaves_with_its_item_and_doesnt_come_back_in_the_morning() -> None:
    card, item = a_card("waiting", "answer")
    with closing(connect()) as database:
        execution_attention.not_now(database, card, MORNING)
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {},
            evidence="Kush cancelled.",
            task_id="",
            now=AT + HOUR,
            resolution="dropped",
        )
        execution_attention.wake(database, MORNING + 60)
        database.commit()
        assert execution_cards.list_cards(database) == []
        assert execution_attention.find(database, card).dismissed
        dismissal = card_dismissals.find(database, card)
        assert dismissal is not None
        assert dismissal.withdrawn_reason == "Its Open item closed: dropped."


def test_a_finding_set_aside_past_its_day_still_holds_its_items_one_card() -> None:
    card, item = a_card("completed")
    with closing(connect()) as database:
        execution_attention.not_now(database, card, MORNING)
        database.commit()
        assert execution_cards.item_card(database, item, besides="", now=END + HOUR) == card


def test_a_finding_that_faded_off_home_isnt_told_to_atlas_as_in_front_of_the_user() -> None:
    card, item = a_card("completed")
    with closing(connect()) as database:
        card_seen.mark(database, [(card, "atlas")], now=AT + 60)
        assert card in open_item_cards.line(database, item, now=AT + HOUR)
        live = open_items_file.render(database, now=AT + HOUR).open_text
        assert f"- Live card: {card}" in live

        assert open_item_cards.line(database, item, now=END + HOUR) == ""
        assert open_item_cards.live(database, item, now=END + HOUR) == []
        faded = open_items_file.render(database, now=END + HOUR).open_text
        assert "- Live card: none" in faded


def test_an_unseen_finding_stays_live_past_end_of_day_until_48h_ceiling() -> None:
    card, item = a_card("completed")
    with closing(connect()) as database:
        assert [each.task_id for each in tidy_up.on_home(database, END + HOUR)] == [card]
        assert open_item_cards.live(database, item, now=END + HOUR) != []
        assert [each.task_id for each in tidy_up.on_home(database, AT + 48 * HOUR - 60)] == [card]

        assert tidy_up.on_home(database, AT + 48 * HOUR) == []
        assert open_item_cards.live(database, item, now=AT + 48 * HOUR) == []


def test_a_finding_first_seen_the_next_day_fades_at_that_days_end() -> None:
    card, _ = a_card("completed")
    next_end = END + 24 * HOUR
    with closing(connect()) as database:
        assert [each.task_id for each in tidy_up.on_home(database, MORNING)] == [card]
        card_seen.mark(database, [(card, "atlas")], now=MORNING)
        assert [each.task_id for each in tidy_up.on_home(database, next_end - 60)] == [card]
        assert tidy_up.on_home(database, next_end) == []


def test_a_finding_seen_late_in_the_day_stays_live_until_the_next_days_end() -> None:
    card, _ = a_card("completed")
    next_end = END + 24 * HOUR
    with closing(connect()) as database:
        card_seen.mark(database, [(card, "atlas")], now=END - 30 * 60)
        assert [each.task_id for each in tidy_up.on_home(database, END + HOUR)] == [card]
        assert tidy_up.on_home(database, next_end) == []


def test_a_finding_that_fades_between_atlass_read_and_its_write_leaves_the_write_standing() -> None:
    card, item = a_card("completed")
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        block = open_items_file.block_of(database, item, now=AT + HOUR)
        assert block is not None and f"- Live card: {card}" in block

        written_at = END + HOUR
        assert open_items.get(database, item) == found
        assert open_items_file.parse(block, now=written_at).item_id == item


def test_a_card_still_to_come_for_an_item_that_closes_is_never_delivered() -> None:
    card, item = a_card("completed")
    tomorrow = MORNING + HOUR
    with closing(connect()) as database:
        database.execute(
            "UPDATE execution_cards SET visible=0,shown_at=NULL,deliver_at=? WHERE task_id=?",
            (tomorrow, card),
        )
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {},
            evidence="Kush cancelled the call.",
            task_id="",
            now=AT + HOUR,
            resolution="dropped",
        )
        execution_cards.deliver_due(database, tomorrow + 60)
        database.commit()
        assert execution_cards.list_cards(database) == []
        assert execution_attention.find(database, card).dismissed


def test_a_card_taken_out_of_view_with_its_work_stays_out_when_its_item_closes() -> None:
    card, item = a_card("stopped")
    with closing(connect()) as database:
        execution_cards.hide(database, card)
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {},
            evidence="Kush cancelled the call.",
            task_id="",
            now=AT + HOUR,
            resolution="dropped",
        )
        database.commit()
        assert card_dismissals.find(database, card) is None


def test_bring_back_refuses_a_card_already_back_on_home() -> None:
    at = datetime.fromtimestamp(AT, UTC)
    routine_id = routine("Friday pipeline", at)
    with closing(connect()) as database:
        saved = routines.find(database, routine_id)
        assert saved is not None
        card = missed_runs.tell(database, saved, AT - HOUR, missed_runs.LATE, AT)
        execution_attention.dismiss(database, card, AT + 60)
        missed_runs.tell(database, saved, AT + HOUR, missed_runs.LATE, AT + HOUR)
        database.commit()
        assert [each.task_id for each in execution_cards.list_cards(database)] == [card]
        assert card_dismissals.find(database, card) is None
        with pytest.raises(ValueError, match="isn't dismissed"):
            execution_attention.bring_back(database, card, AT + 2 * HOUR)
