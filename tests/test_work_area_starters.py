"""The engine's starter table (`atlas/work_area_starters.json`): every start's words are proven by
the skill-picking eval, as the desktop's copy is (`desktop/tests/renderer/work-starters-proven`),
and each skill is one area's."""

import json
from datetime import date
from pathlib import Path

import pytest

from atlas import work_areas

CASES = json.loads(
    (Path(__file__).parents[1] / "evals" / "skill_picking" / "cases.json").read_text()
)["cases"]


def _proven_by(say: str, request: str) -> bool:
    """A start's words in the request: less an unfinished start's trailing space, and less the one
    full stop the desktop adds to a whole sentence the request goes on after."""
    words = say.rstrip()
    return words in request or (words.endswith(".") and words[:-1] in request)


@pytest.mark.parametrize("starter", work_areas.STARTERS, ids=lambda starter: starter["id"])
def test_every_start_is_proven_by_the_skill_picking_eval(starter: work_areas.Starter) -> None:
    proof = [
        case["id"]
        for case in CASES
        if starter["skill"] in case["expected"] and _proven_by(starter["say"], case["request"])
    ]
    assert proof, f'no case pins "{starter["say"]}" to {starter["skill"]}'


def test_each_skill_places_work_in_one_area() -> None:
    areas: dict[str, set[str]] = {}
    for starter in work_areas.STARTERS:
        areas.setdefault(starter["skill"], set()).add(starter["area"])
    assert {skill for skill, held in areas.items() if len(held) > 1} == set()
    assert len(work_areas.STARTERS) == 50
    assert work_areas.area_of_skill("prospecting") == "sales"
    assert work_areas.area_of_skill("no-such-skill") is None


def test_every_start_says_the_day_it_came_to_atlas() -> None:
    days = {one["id"]: date.fromisoformat(one["added_at"]) for one in work_areas.STARTERS}
    assert all(day <= date.today() for day in days.values()), days
