"""Routines to start from: each says in front when its schedule runs, and one Atlas also
suggests goes by that suggestion's name."""

import json
import re
from pathlib import Path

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


def desktop_templates() -> dict[str, tuple[str, str]]:
    """The desktop's own copy, each name to its description and sentence."""
    source = (
        Path(__file__).resolve().parents[2]
        / "desktop/src/renderer/app/routines/routine-templates.ts"
    ).read_text()
    literal = r'"(?:[^"\\]|\\.)*"'
    template = (
        rf"name: ({literal}),\s*description:\s*({literal}),\s*sentence:\s*((?:{literal}\s*\+?\s*)+)"
    )
    return {
        json.loads(name): (
            json.loads(description),
            "".join(json.loads(part) for part in re.findall(literal, sentence)),
        )
        for name, description, sentence in re.findall(template, source)
    }


def test_the_desktops_copy_says_each_template_as_the_engine_does() -> None:
    """Until the composer reads routine.templates and its copy goes."""
    assert desktop_templates() == {t.name: (t.description, t.instruction) for t in TEMPLATES}
