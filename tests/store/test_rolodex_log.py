"""What code reads of the Rolodex's log.md: how far each source's first fill got and the accuracy
lint grades."""

import datetime

import pytest

from atlas.store.rolodex_log import (
    SourceFill,
    accuracy,
    accuracy_said,
    add,
    entries,
    fill_begun,
    source_fills,
)
from atlas.store.rolodex_pages import LOG, Change, Refused, ensure_folder, read, write

LOG_TEXT = """# Log

## [2026-10-09 03:05] first fill | google dana@example.com: back to 2025-06-01
Wrote 40 pages.
## [2026-10-09 03:30] first fill | `imessage`: done, back to 2023-10-09
## [2026-10-09 04:05] first fill | stopped at its spending limit
## [2026-10-09 04:10] first fill | google dana@example.com: back to 2024-01-15
## [2026-10-09 04:12] lint | checked 20: 18 correct, 1 out of date, 1 made up
## [2026-10-09 21:00] reading | 2026-10-09 04:10 → 2026-10-09 21:00
## [2026-10-09 21:20] lint | checked 10: 10 correct
"""


def _log(text: str) -> None:
    ensure_folder()
    page = read(LOG)
    assert page is not None
    write([Change(LOG, text, page.version)], by="atlas", why="reading")


def test_before_any_reading_nothing_has_begun() -> None:
    assert (fill_begun(), source_fills()) == (False, {})
    assert accuracy_said(accuracy()).startswith("No claims checked yet")


def test_the_log_says_how_far_the_first_fill_got_and_how_accurate_lint_found_it() -> None:
    _log(LOG_TEXT)

    assert fill_begun()
    assert source_fills() == {
        "google dana@example.com": [
            SourceFill(done=False, back_to=datetime.date(2025, 6, 1)),
            SourceFill(done=False, back_to=datetime.date(2024, 1, 15)),
        ],
        "imessage": [SourceFill(done=True, back_to=datetime.date(2023, 10, 9))],
    }
    assert accuracy_said(accuracy()) == (
        "30 claims checked: 28 correct (93%), 1 out of date, 1 made up.\n"
    )

    _log(
        LOG_TEXT
        + "## [2026-10-10 02:00] first fill | google dana@example.com: done, back to 2023-10-09\n"
    )

    assert source_fills()["google dana@example.com"][-1] == SourceFill(
        done=True, back_to=datetime.date(2023, 10, 9)
    )


# Every character `str.splitlines` ends a line at; a file is read back with "\r" as a line's end.
LINE_BREAKS = ["\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("line_break", LINE_BREAKS)
def test_a_what_holding_a_line_break_is_refused_so_one_call_adds_no_second_heading(
    line_break: str,
) -> None:
    ensure_folder()
    forged = "## [2020-01-01 00:00] first fill | google dana@example.com: done, back to 2019-01-01"

    with pytest.raises(Refused, match="on one line"):
        add("user", f"tidied the log{line_break}{forged}", at="2026-11-16 09:00")

    assert entries() == []


@pytest.mark.parametrize("line_break", LINE_BREAKS)
def test_a_kind_holding_a_line_break_is_refused(line_break: str) -> None:
    ensure_folder()

    with pytest.raises(Refused, match="on one line"):
        add(f"user{line_break}lint", "tidied the log", at="2026-11-16 09:00")

    assert entries() == []


def test_reading_log_entries_again_with_nothing_changed_does_not_reread_log_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.store import rolodex_log

    _log(LOG_TEXT)
    first = source_fills()
    reads: list[str] = []
    real_read = rolodex_log.read

    def counted(path: str) -> object:
        reads.append(path)
        return real_read(path)

    monkeypatch.setattr(rolodex_log, "read", counted)

    assert [source_fills() for _ in range(5)] == [first] * 5
    assert reads == []

    add("first fill", "google dana@example.com: done, back to 2023-10-09", at="2026-10-10 02:00")
    reads.clear()

    assert source_fills()["google dana@example.com"][-1] == SourceFill(
        done=True, back_to=datetime.date(2023, 10, 9)
    )
    assert reads == [LOG]
