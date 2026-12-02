"""HEARTBEAT.md, OpenClaw's way: it starts with only a comment, counts as empty with only blank
lines, comments, headings or empty list marks, holds one standing check per line once each, and
stays within its size."""

import pytest

from atlas import paths
from atlas.store import heartbeat_file


def test_it_starts_empty() -> None:
    assert heartbeat_file.checks() == []


def test_comments_headings_and_empty_marks_are_not_checks() -> None:
    text = "<!-- a note -->\n# Checks\n\n- \n- [ ]\n```\n- Watch for any charge over $100\n"
    assert heartbeat_file.checks(text) == ["Watch for any charge over $100"]


def test_a_check_is_added_once_and_removed() -> None:
    heartbeat_file.add("Watch for any charge over $100")
    assert heartbeat_file.add("watch for any charge over  $100") == [
        "Watch for any charge over $100"
    ]
    assert "- Watch for any charge over $100" in paths.heartbeat_file().read_text()
    assert heartbeat_file.remove("Watch for any charge over $100") == []


def test_it_stays_within_its_size() -> None:
    for number in range(60):
        try:
            heartbeat_file.add(f"Watch customer number {number} for going quiet this quarter")
        except ValueError as error:
            assert "at most" in str(error)
            break
    else:
        pytest.fail("HEARTBEAT.md grew past its size")
    assert len(paths.heartbeat_file().read_text()) <= heartbeat_file.MOST_CHARS
