"""HEARTBEAT.md, OpenClaw's way: it starts with only a comment, counts as empty with only blank
lines, comments, headings or empty list marks, holds one standing check per line once each, and
stays within its size. An area's check is its line led by the area's name and Tune's mark, one per
area."""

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


def test_an_areas_check_leads_with_the_areas_name_and_is_read_back_with_its_area() -> None:
    heartbeat_file.add("Watch for any charge over $100")
    heartbeat_file.add("Watch Fieldline's pricing page", "marketing")
    heartbeat_file.add("Anything Fieldline launches", "marketing")

    assert heartbeat_file.checks() == [
        "Watch for any charge over $100",
        "Marketing (Tune): Anything Fieldline launches",
    ]
    assert heartbeat_file.kept() == [
        heartbeat_file.Check("Watch for any charge over $100", None),
        heartbeat_file.Check("Anything Fieldline launches", "marketing"),
    ]
    assert heartbeat_file.remove("Anything Fieldline launches", "marketing") == [
        "Watch for any charge over $100"
    ]


def test_only_a_line_with_tunes_mark_is_an_areas() -> None:
    text = (
        "- sales (Tune): Tell me when a deal over $50k closes\n"
        "- Sales: send me weekly numbers\n"
        "- Pricing (Tune): watch Fieldline\n"
    )
    assert heartbeat_file.kept(text) == [
        heartbeat_file.Check("Tell me when a deal over $50k closes", "sales"),
        heartbeat_file.Check("Sales: send me weekly numbers", None),
        heartbeat_file.Check("Pricing (Tune): watch Fieldline", None),
    ]
