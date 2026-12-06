"""Routines to start from: each says in front when its schedule runs and ends on who gets the
result and what happens when nothing is new, the list says it in a line or two, and one Atlas
also suggests goes by that suggestion's name."""

import re

from atlas.store.routine_suggestions import CATALOGUE
from atlas.store.routine_templates import TEMPLATES

# Each template's schedule, and the words its instruction starts with.
WHEN = {
    "replies-i-owe": ("0 8 * * 1-5", "Every weekday at 8 am, "),
    "meeting-prep": ("0 8 * * 1-5", "Every weekday at 8 am, "),
    "week-ahead": ("0 18 * * 0", "Every Sunday at 6 pm, "),
    "pipeline-recap": ("0 8 * * 1", "Every Monday at 8 am, "),
    "deals-gone-quiet": ("0 16 * * 5", "Every Friday at 4 pm, "),
    "customer-check-ins": ("0 9 1 * *", "On the 1st of every month at 9 am, "),
    "overnight-prospecting": ("0 3 * * 1-5", "Every weekday at 3 am, "),
    "account-news": ("0 7 * * 1", "Every Monday at 7 am, "),
    "manager-one-on-one-prep": ("0 7 * * 1-5", "Every weekday at 7 am, "),
    "companies-to-contact": ("0 8 * * 1", "Every Monday at 8 am, "),
}


def test_each_template_says_in_front_when_its_schedule_runs() -> None:
    assert {t.id: (t.schedule, t.instruction[: len(WHEN[t.id][1])]) for t in TEMPLATES} == WHEN


def test_a_template_atlas_also_suggests_goes_by_the_suggestions_name() -> None:
    """A picked template is saved under its name, which holds the suggestion back."""
    suggested = {s.id: s.name for s in CATALOGUE}

    assert {t.id: t.name for t in TEMPLATES if t.id in suggested} == {
        "replies-i-owe": "Replies I owe",
        "week-ahead": "Week ahead",
        "customer-check-ins": "Customer check-ins",
        "overnight-prospecting": "Overnight prospecting",
        "account-news": "Account news",
        "manager-one-on-one-prep": "Manager 1:1 prep",
        "companies-to-contact": "Companies to contact this week",
    }
    assert all(suggested[t.id] == t.name for t in TEMPLATES if t.id in suggested)


def test_each_template_ends_saying_who_gets_the_result_and_what_happens_when_nothing_is_new() -> (
    None
):
    for t in TEMPLATES:
        delivered, nothing_new = re.split(r"(?<=\.) ", " ".join(t.instruction.split()))[-2:]
        assert re.search(r" comes? to me as this routine's result", delivered), t.id
        assert re.fullmatch(
            r"When .+, (finish quietly without telling me|send me one line saying so)\.",
            nothing_new,
        ), t.id


def test_the_list_says_each_in_a_line_or_two_never_its_instruction() -> None:
    for t in TEMPLATES:
        assert 0 < len(t.description) < 150, t.id
        assert len(t.instruction) > len(t.description), t.id
