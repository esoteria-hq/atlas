"""Group pages through the page store's public functions: a team or a buying committee kept as
its own page beside people and companies, linking its members, its top block checked like theirs
(.scratch/atlas-memory/spec.md, The Rolodex)."""

import pytest

from atlas.store.rolodex_pages import Change, Refused, links, listed, read, search, write

COMMITTEE = """---
kind: group
name: Northwind buying committee
company: companies/northwind
members: [people/priya-shah, people/raj-mehta]
updated: 2026-10-30
---

# Northwind buying committee

Decides the Northwind pilot. [[people/priya-shah]] leads it; [[people/raj-mehta]] signs.

Uncertainties: whether finance has a seat on it.
"""


def test_a_group_page_is_kept_listed_and_linked_to_its_members() -> None:
    write([Change("groups/northwind-buying-committee.md", COMMITTEE)], by="atlas", why="reading")

    page = read("groups/northwind-buying-committee.md")
    assert page is not None and page.top is not None
    assert (page.top.kind, page.top.name) == ("group", "Northwind buying committee")
    assert [p.path for p in listed("group")] == ["groups/northwind-buying-committee.md"]
    assert [p.path for p in listed("person")] == []
    assert links("groups/northwind-buying-committee.md")[0] == [
        "companies/northwind.md",
        "people/priya-shah.md",
        "people/raj-mehta.md",
    ]
    assert links("people/priya-shah.md")[1] == ["groups/northwind-buying-committee.md"]
    assert [hit.page.path for hit in search("buying committee").hits] == [
        "groups/northwind-buying-committee.md"
    ]


def test_a_page_linking_a_group_is_linked_to_it() -> None:
    write([Change("groups/northwind-buying-committee.md", COMMITTEE)], by="atlas", why="reading")
    person = (
        "---\nkind: person\nname: Dana Cole\nupdated: 2026-10-30\n---\n\n# Dana Cole\n\n"
        "Sits in on [[groups/northwind-buying-committee]].\n\nUncertainties: none.\n"
    )

    write([Change("people/dana-cole.md", person)], by="atlas", why="reading")

    assert links("groups/northwind-buying-committee.md")[1] == ["people/dana-cole.md"]


def test_a_group_whose_members_are_not_person_pages_is_refused() -> None:
    bad = COMMITTEE.replace(
        "members: [people/priya-shah, people/raj-mehta]", "members: [Priya, companies/northwind]"
    )

    with pytest.raises(Refused, match="members are person pages' paths"):
        write([Change("groups/northwind-buying-committee.md", bad)], by="atlas", why="reading")


def test_a_group_with_no_members_is_refused() -> None:
    bad = COMMITTEE.replace("members: [people/priya-shah, people/raj-mehta]\n", "")

    with pytest.raises(Refused, match="members"):
        write([Change("groups/northwind-buying-committee.md", bad)], by="atlas", why="reading")


def test_a_group_takes_no_handles() -> None:
    bad = COMMITTEE.replace("updated:", "handles: [committee@northwind.com]\nupdated:")

    with pytest.raises(Refused, match="unknown field 'handles'"):
        write([Change("groups/northwind-buying-committee.md", bad)], by="atlas", why="reading")
