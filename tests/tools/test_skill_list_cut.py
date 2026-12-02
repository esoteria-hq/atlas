"""An over-budget skill list cuts its descriptions as `description_cut` does and ends with Grok
Bot's line saying so, or with the omitted line alone when skills were left out, the line counting
against the list's room; a cut list still reads back as listing every skill unchanged, while a
description changed since still shows."""

from typing import Any

from atlas.tools.instruction_parts import OMITTED, SHORTENED, skill_list, skill_list_changes
from tests.tools.skill_descriptions import AUTOMATION_BUILDER, BY_NAME


def _skill(name: str, description: str, origin: str = "bundled") -> dict[str, Any]:
    return {"id": f"{origin}:{name}", "name": name, "description": description, "origin": origin}


SKILLS = [_skill(name, description) for name, description in BY_NAME.items()]
WHOLE = [f"- {name}: {description}" for name, description in BY_NAME.items()]
HEADS = [f"- {name}" for name in BY_NAME]


def _size(lines: list[str]) -> int:
    return sum(len(line) + 1 for line in lines)


# Room for every description cut to about 150 characters, and for a line under the list.
ABOUT_150 = _size(HEADS) + 7 * 152 + 130


def test_a_list_that_fits_is_whole() -> None:
    assert skill_list(SKILLS, room=_size(WHOLE)) == WHOLE


def test_a_cut_list_keeps_each_skill_and_the_sentence_saying_when_to_use_it() -> None:
    lines = skill_list(SKILLS, room=ABOUT_150)

    assert _size(lines) <= ABOUT_150
    assert [line.split(": ", 1)[0] for line in lines if line.startswith("- ")] == HEADS
    assert (
        "- activecampaign-automation-builder: Use when the user wants to build workflows, set up "
        "triggers, create drip sequences, or debug why an automation isn't working."
    ) in lines


def test_an_uncut_list_has_no_line_about_cutting() -> None:
    assert SHORTENED not in skill_list(SKILLS, room=_size(WHOLE))


def test_a_cut_list_ends_with_groks_line_about_cutting_inside_its_room() -> None:
    lines = skill_list(SKILLS, room=ABOUT_150)

    assert lines[-1] == SHORTENED
    assert not SHORTENED.startswith("- ")
    assert _size(lines) <= ABOUT_150


def test_a_list_cut_to_names_alone_ends_with_groks_line_about_cutting() -> None:
    room = _size(HEADS) + len(SHORTENED) + 1

    assert skill_list(SKILLS, room=room) == [*HEADS, SHORTENED]


def test_a_list_that_leaves_skills_out_ends_with_the_omitted_line_alone() -> None:
    own = [_skill(f"my-way-{n}", "How I like this done.", "personal") for n in range(40)]
    room = _size(HEADS) + 200

    lines = skill_list([*SKILLS, *own], room=room)

    assert lines[-1] == OMITTED
    assert SHORTENED not in lines
    assert _size(lines) <= room
    assert set(HEADS) <= {line.split(": ", 1)[0] for line in lines}


def test_names_alone_and_the_line_past_the_room_leave_a_skill_out() -> None:
    own = [_skill("my-way", "How I like this done.", "personal")]
    # Room for every name beside the omitted line, but not beside the longer line about cutting.
    room = _size([*HEADS, "- my-way"]) + len(OMITTED) + 1

    lines = skill_list([*SKILLS, *own], room=room)

    assert lines == [*HEADS, OMITTED]


def test_built_in_skills_past_the_room_are_named_with_groks_line_about_cutting() -> None:
    # Built-in skills are never left out, so none was omitted: their descriptions were dropped.
    assert skill_list(SKILLS, room=10) == [*HEADS, SHORTENED]


def test_a_cut_list_reads_back_as_listing_every_skill_unchanged() -> None:
    for room in (_size(WHOLE) - 300, ABOUT_150, _size(HEADS) + 7 * 70 + 130):
        frozen = "\n".join(["# Skills", *skill_list(SKILLS, room=room)])

        assert skill_list_changes(SKILLS, frozen) == ([], []), frozen


def test_a_description_changed_since_the_list_was_cut_reads_back_as_changed() -> None:
    frozen = "\n".join(["# Skills", *skill_list(SKILLS, room=ABOUT_150)])
    grown = _skill("activecampaign-automation-builder", f"{AUTOMATION_BUILDER} Also for forms.")
    live = [grown if skill["name"] == grown["name"] else skill for skill in SKILLS]

    added, gone = skill_list_changes(live, frozen)

    assert added == [f"- {grown['name']}: {grown['description']}"]
    assert gone == []
