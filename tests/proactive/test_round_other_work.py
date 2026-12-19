"""Cards shown to a round reflect Home liveness, including Findings that already faded off Home."""

from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas import config
from atlas.proactive import round_messages, round_other_work
from atlas.store import (
    card_moments,
    card_seen,
    execution_attention,
    open_items,
    other_work,
)
from atlas.store.db import connect
from tests.api.document_records import work

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
END = datetime(2026, 10, 10, 0, 0, tzinfo=UTC).timestamp()
MORNING = datetime(2026, 10, 10, 12, 0, tzinfo=UTC).timestamp()
HOUR = 3600.0
ZONE = ZoneInfo("America/New_York")


@pytest.fixture(autouse=True)
def in_new_york() -> None:
    config.save_rep_timezone("America/New_York")


def _seed_card(
    title: str, status: str, wait: str | None = None, *, goal_key: str = "kush"
) -> tuple[str, str]:
    task = work("event", "Atlas looked", datetime.fromtimestamp(AT, UTC))
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": goal_key,
                "text": f"{title} open item",
                "done_when": "Settled",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence="Source email.",
            task_id="",
            now=AT,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id,communication) VALUES(?,NULL,?,?,'event',"
            "'o',1,?,?,'Details.')",
            (task.id, title, AT, AT, item.id),
        )
        database.execute(
            "UPDATE tasks SET status=?,wait_reason=? WHERE id=?", (status, wait, task.id)
        )
        database.commit()
    return task.id, item.id


def test_recent_cards_marks_faded_finding_as_faded_and_not_live() -> None:
    card_id, _ = _seed_card("Kush replied", "completed")
    with closing(connect()) as database:
        card_seen.mark(database, [(card_id, "atlas")], now=AT + 60)
        before_fade = other_work.recent_cards(database, AT - HOUR, now=AT + HOUR)
        assert [(c.task_id, c.state) for c in before_fade] == [(card_id, "live")]

        after_fade = other_work.recent_cards(database, AT - HOUR, now=END + HOUR)
        assert [(c.task_id, c.state) for c in after_fade] == [(card_id, "faded")]

        rendered_live = round_other_work.cards(database, AT - HOUR, ZONE, now=AT + HOUR)
        assert "in front of the user since" in rendered_live

        rendered_faded = round_other_work.cards(database, AT - HOUR, ZONE, now=END + HOUR)
        assert "faded off Home" in rendered_faded
        assert "no longer in front of the user" in rendered_faded
        assert "in front of the user since" not in rendered_faded


def test_recent_cards_marks_finding_past_its_card_moment_as_faded() -> None:
    card_id, _ = _seed_card("Noon call reminder", "completed", goal_key="noon")
    with closing(connect()) as database:
        card_moments.keep(database, card_id, AT + HOUR, "before the noon call")
        database.commit()

        still_live = other_work.recent_cards(database, AT - HOUR, now=AT + HOUR - 60)
        assert [(c.task_id, c.state) for c in still_live] == [(card_id, "live")]

        faded = other_work.recent_cards(database, AT - HOUR, now=AT + 2 * HOUR)
        assert [(c.task_id, c.state) for c in faded] == [(card_id, "faded")]


def test_waiting_card_stays_live_and_round_opening_distinguishes_faded() -> None:
    faded_id, _ = _seed_card("Yesterday's finding", "completed", goal_key="yesterday")
    waiting_id, _ = _seed_card("Needs your reply", "waiting", "answer", goal_key="waiting")
    set_aside_id, _ = _seed_card("Set aside card", "completed", goal_key="aside")
    with closing(connect()) as database:
        card_seen.mark(database, [(faded_id, "atlas"), (waiting_id, "atlas")], now=AT + 60)
        execution_attention.not_now(database, set_aside_id, MORNING)
        database.commit()

        found = {
            c.task_id: c.state for c in other_work.recent_cards(database, AT - HOUR, now=END + HOUR)
        }
        assert found == {faded_id: "faded", waiting_id: "live", set_aside_id: "set_aside"}

        opening = round_messages.opening(database, None, END + HOUR, now=END + HOUR).text
        cards_section = next(
            part
            for part in opening.split("\n\n")
            if part.startswith("Atlas's cards in the last few days")
        )
        faded_line = next(line for line in cards_section.splitlines() if faded_id in line)
        waiting_line = next(line for line in cards_section.splitlines() if waiting_id in line)
        assert "faded off Home" in faded_line
        assert "in front of the user since" not in faded_line
        assert "in front of the user since" in waiting_line
