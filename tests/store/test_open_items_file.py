"""OPEN_ITEMS.md and CLOSED_ITEMS.md: every Open item as one block, rendered from the store after
each change, and a block Atlas writes parsed back with every problem named at once."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import paths
from atlas.store import open_items, open_items_file
from atlas.store.db import connect

NOW = datetime(2026, 10, 27, 9, 0, tzinfo=UTC).timestamp()
LATER = datetime(2026, 11, 3, 9, 0, tzinfo=UTC).timestamp()

REVIEW = {
    "goal_key": "pr-42-review",
    "text": "PR #42 review",
    "done_when": "merged",
    "waiting_on": "them",
    "people": ["Sasha"],
    "check_at": LATER,
    "check_reason": "Sasha said he'd reply by Monday",
    "deadline": datetime(2026, 10, 30, 17, 0, tzinfo=UTC).timestamp(),
}


def added(database: sqlite3.Connection, values: dict[str, Any] = REVIEW) -> open_items.Item:
    return open_items.add(database, dict(values), evidence="Sasha's email.", task_id="t", now=NOW)


def test_an_open_item_is_one_block_in_open_items_md() -> None:
    with closing(connect()) as database:
        item = added(database)
    text = paths.open_items_file().read_text()
    assert f"## PR #42 review (id: {item.id})\n" in text
    for line in (
        "- Done when: merged",
        "- Deadline: 2026-10-30 17:00",
        "- Opened: 2026-10-27",
        "- People: Sasha",
        "- Whose move: them",
        "- Tracking: active",
        "- Next check: 2026-11-03 09:00 (Sasha said he'd reply by Monday)",
        "- Live card: none",
        "- Decisions asked: none",
        "- Already told: none",
    ):
        assert line in text


def test_a_closed_item_moves_to_closed_items_md_with_when_and_why() -> None:
    with closing(connect()) as database:
        item = added(database)
        open_items.change(
            database,
            item.id,
            1,
            {},
            evidence="Merged.",
            task_id="t",
            now=LATER,
            resolution="fulfilled",
        )
    assert item.id not in paths.open_items_file().read_text()
    closed = paths.closed_items_file().read_text()
    assert f"## PR #42 review (id: {item.id})" in closed
    assert "- Closed: 2026-11-03, done" in closed
    # Its Closed line says where it stands: it is no longer tracked or checked.
    assert "- Tracking:" not in closed
    assert "- Next check:" not in closed


def test_a_written_block_parses_back_to_the_items_values() -> None:
    with closing(connect()) as database:
        item = added(database)
        document = open_items_file.render(database, now=NOW)
        block = document.open_text.split("\n## ", 1)[1]
        parsed = open_items_file.parse("## " + block, now=NOW)
    assert parsed.item_id == item.id
    for name in (
        "text",
        "done_when",
        "waiting_on",
        "people",
        "check_at",
        "check_reason",
        "deadline",
    ):
        assert parsed.values[name] == REVIEW[name]
    assert parsed.values["monitoring"] == "active"


def test_a_bad_block_is_refused_naming_every_problem() -> None:
    text = (
        "## Kush's intro call\n"
        "- Done when: replied\n"
        "- Deadline: next Tuesday\n"
        "- Opened: 2026-10-23\n"
        "- People: Kush\n"
        "- Whose move: maybe\n"
        "- Tracking: active\n"
        "- Next check: 2026-11-02 09:00\n"
        "- Live card: card-12345678\n"
    )
    with pytest.raises(ValueError) as refused:
        open_items_file.parse(text, now=NOW)
    message = str(refused.value)
    assert "Deadline" in message and "Whose move" in message
    assert "Next check" in message and "Live card" not in message


def test_a_block_without_a_line_is_refused() -> None:
    with pytest.raises(ValueError, match="Missing line: Whose move"):
        open_items_file.parse(
            "## Kush's intro call\n- Done when: replied\n- Deadline: none\n- Opened: 2026-10-23\n"
            "- People: Kush\n- Tracking: active\n- Next check: none (waiting for Kush)\n",
            now=NOW,
        )


def test_forget_everything_leaves_both_files_empty_of_items() -> None:
    with closing(connect()) as database:
        item = added(database)
        open_items.forget_all(database)
    assert item.id not in paths.open_items_file().read_text()
    assert item.id not in paths.closed_items_file().read_text()


@pytest.mark.parametrize("when", ["now", "2026-10-27 08:59", "2026-10-27 09:00"])
def test_a_next_check_of_now_or_a_time_passed_is_due_at_the_write(when: str) -> None:
    # Issue 67: the Coordinator's one change, an item's check set to now, was refused when the
    # minute it wrote had passed by the time the write was checked, and "now" wasn't a time.
    parsed = open_items_file.parse(
        "## Kush's intro call\n- Done when: replied\n- Deadline: none\n- Opened: 2026-10-23\n"
        "- People: Kush\n- Whose move: them\n- Tracking: active\n"
        f"- Next check: {when} (his reply came in)\n",
        now=NOW,
    )
    assert parsed.values["check_at"] == "now"
    assert parsed.values["check_reason"] == "his reply came in"


LINES = (
    "## Kush's intro call\n- Done when: replied\n- Deadline: none\n- Opened: 2026-10-23\n"
    "- People: Kush\n- Whose move: them\n- Tracking: active\n"
    "- Next check: none (waiting for Kush)\n"
)


def test_notes_after_the_blank_line_stay_notes_though_they_start_like_a_line() -> None:
    notes = "- People: Priya joined the thread too.\n  - Done when: she signs, per her email."
    parsed = open_items_file.parse(LINES + "\n" + notes + "\n", now=NOW)
    assert parsed.values["people"] == ["Kush"]
    assert parsed.values["done_when"] == "replied"
    assert parsed.values["notes"] == notes


def test_a_closed_blocks_closed_line_is_passed_over_when_it_is_copied_to_reopen() -> None:
    with closing(connect()) as database:
        item = added(database, {**REVIEW, "notes": "Sasha asked for one more test."})
        open_items.change(
            database,
            item.id,
            1,
            {},
            evidence="Merged.",
            task_id="t",
            now=LATER,
            resolution="fulfilled",
        )
        closed = open_items_file.block_of(database, item.id, now=LATER)
    assert closed is not None and "- Closed:" in closed
    reopened = closed.replace(
        "- Whose move: them\n",
        "- Whose move: them\n- Tracking: active\n- Next check: none (waiting for Sasha)\n",
    )
    parsed = open_items_file.parse(reopened, now=LATER)
    assert parsed.values["notes"] == "Sasha asked for one more test."


@pytest.mark.parametrize("heading", ["## Kush's intro call (id: )", "## Kush's intro call (id:)"])
def test_an_empty_id_is_no_part_of_the_heading(heading: str) -> None:
    parsed = open_items_file.parse(LINES.replace("## Kush's intro call", heading), now=NOW)
    assert parsed.item_id is None
    assert parsed.values["text"] == "Kush's intro call"


# Live run 2026-11-17-01-59-13-1892 (Tartu, F12): the hold ended at 03:15, and at 02:55 the
# Comeback moved the item's check to 03:20, after it, with the user's go-ahead still owed.
TARTU = (
    "## Tartu hold\n- Done when: the user says go or drop\n- Deadline: 2026-10-27 10:15\n"
    "- Opened: 2026-10-27\n- People: none\n- Whose move: {move}\n- Tracking: active\n"
    "- Next check: {check} (look again)\n"
)


def test_a_check_after_a_deadline_the_user_still_owes_is_refused() -> None:
    with pytest.raises(ValueError) as refused:
        open_items_file.parse(TARTU.format(move="user", check="2026-10-27 10:20"), now=NOW)
    assert (
        "Next check is after the Deadline, and the move is the user's: set it inside the last "
        "hour before the Deadline, so they hear of it in time." in str(refused.value)
    )
    inside = open_items_file.parse(TARTU.format(move="user", check="2026-10-27 09:45"), now=NOW)
    assert inside.values["check_at"] == datetime(2026, 10, 27, 9, 45, tzinfo=UTC).timestamp()


@pytest.mark.parametrize(
    ("move", "now"),
    [
        # Someone else's reply due by then: a check after it sees whether it came.
        ("them", NOW),
        # A deadline already passed: a check after it sees how it ended.
        ("user", datetime(2026, 10, 27, 10, 16, tzinfo=UTC).timestamp()),
    ],
)
def test_a_check_after_a_deadline_is_kept_otherwise(move: str, now: float) -> None:
    parsed = open_items_file.parse(TARTU.format(move=move, check="2026-10-27 10:20"), now=now)
    assert parsed.values["check_at"] == datetime(2026, 10, 27, 10, 20, tzinfo=UTC).timestamp()


def test_a_write_that_starts_while_another_is_replacing_its_files_spoils_neither(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with closing(connect()) as database, closing(connect()) as engines:
        item = added(database)
        replace = open_items_file.os.replace
        interleaved: list[bool] = []

        def another_write_first(staged: str, path: str) -> None:
            if not interleaved:
                interleaved.append(True)
                open_items_file.write(engines)
            replace(staged, path)

        monkeypatch.setattr(open_items_file.os, "replace", another_write_first)
        open_items_file.write(database)

    assert interleaved
    assert f"(id: {item.id})" in paths.open_items_file().read_text()
    assert not list(paths.open_items_file().parent.glob("*.tmp"))
