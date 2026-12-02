"""A skill description cut to a length the way Grok Bot cuts one: its "Use when…" sentence kept,
else ended at a sentence, clause or word end, never mid-word or on a dangling word, never past its
length."""

import json
import re

import pytest

from atlas.skills.catalog import catalog, metadata
from atlas.tools.description_cut import cut
from tests.tools.skill_descriptions import (
    AUTOMATION_BUILDER,
    CONFERENCE_CALLS,
    EXA_FETCH,
    KNOWLEDGE_CAPTURE,
    MEETING_PREP,
    PROTO_CODEBASE,
    STATUS_REPORT,
)


def test_a_description_that_fits_is_unchanged() -> None:
    assert cut(AUTOMATION_BUILDER, len(AUTOMATION_BUILDER)) == AUTOMATION_BUILDER


@pytest.mark.parametrize(
    ("description", "longest", "expected"),
    [
        # The second sentence says when to use the skill; the first doesn't fit beside it.
        (
            AUTOMATION_BUILDER,
            138,
            "Use when the user wants to build workflows, set up triggers, create drip sequences, "
            "or debug why an automation isn't working.",
        ),
        # The first sentence fits beside it, the second (skipped) doesn't, and the end is dropped.
        (
            EXA_FETCH,
            110,
            "Read a webpage's full content using Exa… Use when you have a specific URL and need "
            "its contents…",
        ),
        (EXA_FETCH, 64, "Use when you have a specific URL and need its contents…"),
        (
            CONFERENCE_CALLS,
            170,
            "Build multi-party calls using Twilio Conference… Use this skill for any contact "
            "center, support line, or scenario requiring transfers, holds, or multi-party calls.",
        ),
    ],
)
def test_a_cut_keeps_the_sentence_saying_when_to_use_the_skill(
    description: str, longest: int, expected: str
) -> None:
    assert cut(description, longest) == expected


@pytest.mark.parametrize(
    ("description", "longest", "expected"),
    [
        # A sentence end near the length.
        (
            MEETING_PREP,
            110,
            "Prepare for an upcoming meeting — surface context from past meetings, related docs, "
            "and attendee information…",
        ),
        (
            KNOWLEDGE_CAPTURE,
            110,
            "Transform conversations and discussions into structured documentation pages in "
            "Notion…",
        ),
        # The "Use this skill for…" sentence is longer than the room, so the cut falls back.
        (CONFERENCE_CALLS, 64, "Build multi-party calls using Twilio Conference…"),
        # A clause end: the comma after the examples in brackets, its comma dropped.
        (
            PROTO_CODEBASE,
            138,
            'When the user wants Atlas to learn their app before prototyping in it ("learn our '
            'codebase", "map our components and screens")…',
        ),
        # A word end, its dangling "for a" dropped.
        (
            STATUS_REPORT,
            138,
            "Generate project status reports from Jira issues and publish to Confluence. When an "
            "agent needs to: (1) Create a status report…",
        ),
    ],
)
def test_a_cut_without_such_a_sentence_ends_at_a_sentence_clause_or_word(
    description: str, longest: int, expected: str
) -> None:
    assert cut(description, longest) == expected


def _bundled() -> list[str]:
    return [
        " ".join(str(skill.get("description", "")).split())
        for skill in json.loads(metadata(catalog()))
        if skill.get("origin") == "bundled"
    ]


_DANGLING = {"a", "an", "and", "of", "or", "the", "to", "for", "with", "in", "on", "by", "from"}


def test_no_cut_of_a_bundled_description_passes_its_length_or_ends_mid_word() -> None:
    descriptions = _bundled()
    assert len(descriptions) > 300
    for description in descriptions:
        for longest in (60, 64, 110, 138, 200):
            shortened = cut(description, longest)
            assert len(shortened) <= longest, (description, longest)
            if shortened == description:
                continue
            at = 0
            for part in (part.strip() for part in shortened.split("…")):
                if not part:
                    continue
                at = description.find(part, at)
                assert at != -1, (shortened, description)
                at += len(part)
                follows = description[at : at + 1]
                assert not re.match(r"\w", follows), ("mid-word", shortened, description)
                assert part.split()[-1].lower() not in _DANGLING, ("dangling", shortened)
                assert part.count("`") % 2 == 0, ("open code span", shortened)
