"""The Rolodex's list as the app reads it, a screen at a time: one tab's rows in the list's order
with every tab's count, a Find's pages on every tab, the people a meeting's guests are, Within
reach as far as it is shown, and the area boards' lists (audit 2026-11-16, issue 08: the whole
list was answered at once, 2.65 MB and half a second on the event loop for 5,000 people)."""

from typing import Any

from atlas.store.rolodex_pages import Change, write
from tests.api.rpc import Rpc

type Json = dict[str, Any]


def person(slug: str, name: str, *lines: str) -> Change:
    top = "\n".join(lines)
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\n{top}\nupdated: 2026-10-01\n---\n\n"
        f"# {name}\n\nUncertainties: none.\n",
    )


def paths(answer: Json) -> list[str]:
    return [page["path"] for page in answer["pages"]]


def counts(answer: Json) -> dict[str, int]:
    return {each["tab"]: each["count"] for each in answer["counts"]}


def test_the_list_answers_one_tabs_rows_a_page_at_a_time_with_every_tabs_count(rpc: Rpc) -> None:
    write(
        [person(f"client-{i:02d}", f"Client {i:02d}", "relationship: client") for i in range(5)]
        + [
            person("pat-prospect", "Pat Prospect", "relationship: prospect"),
            person("pia-pitch", "Pia Pitch", "pitch: true"),
            Change(
                "companies/acme.md",
                "---\nkind: company\nname: Acme\nupdated: 2026-10-01\n---\n\n"
                "Uncertainties: none.\n",
            ),
        ],
        by="atlas",
        why="reading",
    )

    first = rpc.call("rolodex.pages", {"tab": "clients", "limit": 2})
    second = rpc.call("rolodex.pages", {"tab": "clients", "limit": 2, "skip": 2})
    last = rpc.call("rolodex.pages", {"tab": "clients", "limit": 2, "skip": 4})

    assert paths(first) == ["people/client-00.md", "people/client-01.md"]
    assert paths(second) == ["people/client-02.md", "people/client-03.md"]
    assert paths(last) == ["people/client-04.md"]
    assert (first["more"], second["more"], last["more"]) == (True, True, False)
    assert counts(first) == counts(last)
    assert counts(first) == {
        **{tab: 0 for tab in counts(first)},
        "all": 6,
        "clients": 5,
        "prospects": 1,
        "pitches": 1,
        "companies": 1,
    }
    assert paths(rpc.call("rolodex.pages", {"tab": "companies"})) == ["companies/acme.md"]


def test_the_list_reads_whom_the_user_owes_then_who_waits_then_who_went_quiet_then_the_latest(
    rpc: Rpc,
) -> None:
    # The fixtures' clock reads 2026-10-09: twelve days quiet with a client is going cold.
    write(
        [
            person("a-quiet", "Ann Quiet", "relationship: client", "last_touch: 2026-09-20"),
            person("b-recent", "Bo Recent", "relationship: client", "last_touch: 2026-10-08"),
            person("c-never", "Cy Never", "relationship: client"),
            person(
                "d-waits",
                "Di Waits",
                "relationship: client",
                "waiting_on_user: true",
                "last_touch: 2026-10-07",
            ),
            person(
                "e-owed",
                "Ed Owed",
                "relationship: client",
                "last_touch: 2026-10-01",
                "owes:\n  - {who: user, what: send the deck, source: raw/2026/10/gm-1.md}",
            ),
            person("f-vendor", "Fay Vendor", "relationship: vendor", "last_touch: 2026-01-01"),
            Change("raw/2026/10/gm-1.md", "From ed@owed.com: send the deck?\n"),
        ],
        by="atlas",
        why="reading",
    )

    clients = rpc.call("rolodex.pages", {"tab": "clients"})

    assert paths(clients) == [
        "people/e-owed.md",
        "people/d-waits.md",
        "people/a-quiet.md",
        "people/b-recent.md",
        "people/c-never.md",
    ]
    assert paths(rpc.call("rolodex.pages", {"tab": "cold"})) == ["people/a-quiet.md"]
    assert paths(rpc.call("rolodex.pages", {"tab": "owed"})) == ["people/e-owed.md"]
    quiet = next(page for page in clients["pages"] if page["path"] == "people/a-quiet.md")
    assert quiet["shown_on"] == ["all", "clients", "cold"]


def test_a_find_answers_its_pages_on_every_tab_with_their_counts(rpc: Rpc) -> None:
    write(
        [
            person("lena-ito", "Lena Ito", "relationship: client"),
            person("lena-park", "Lena Park", "pitch: true"),
            person("leo-ray", "Leo Ray", "relationship: client"),
        ],
        by="atlas",
        why="reading",
    )

    found = rpc.call("rolodex.pages", {"words": "lena", "tab": "clients"})

    assert sorted(paths(found)) == ["people/lena-ito.md", "people/lena-park.md"]
    assert {page["path"]: page["shown_on"] for page in found["pages"]} == {
        "people/lena-ito.md": ["all", "clients"],
        "people/lena-park.md": ["pitches"],
    }
    assert {tab: n for tab, n in counts(found).items() if n} == {
        "all": 1,
        "clients": 1,
        "pitches": 1,
    }


def test_a_meetings_guests_are_found_by_address_or_name_whatever_their_tab(rpc: Rpc) -> None:
    write(
        [
            person("dana-kim", "Dana K.", "handles: [dana.kim@keelmarine.com]"),
            person("raj-mehta", "Raj Mehta", "pitch: true"),
            person("ola-berg", "Ola Berg", "handles: [OLA@initech.com]", "relationship: vendor"),
            person("someone-else", "Someone Else", "relationship: client"),
        ],
        by="atlas",
        why="reading",
    )

    guests = rpc.call(
        "rolodex.pages",
        {"named": ["Dana Kim", "Raj Mehta", "ola@initech.com", "stranger@x.com"], "limit": 1},
    )

    assert sorted(paths(guests)) == [
        "people/dana-kim.md",
        "people/ola-berg.md",
        "people/raj-mehta.md",
    ]
    assert guests["more"] is False


def test_within_reach_answers_as_many_as_it_shows_and_how_many_there_are(rpc: Rpc) -> None:
    write(
        [person("hub", "Hub Person", "relationship: client", "last_touch: 2026-10-08")]
        + [
            Change(
                f"people/friend-{i}.md",
                f"---\nkind: person\nname: Friend {i}\nupdated: 2026-10-01\n---\n\n"
                "Knows [[people/hub]].\n\nUncertainties: none.\n",
            )
            for i in range(6)
        ],
        by="atlas",
        why="reading",
    )

    four = rpc.call("rolodex.pages", {"reach": 4})
    unasked = rpc.call("rolodex.pages", {"skip": 50})

    assert [entry["page"]["name"] for entry in four["within_reach"]] == [
        "Friend 0",
        "Friend 1",
        "Friend 2",
        "Friend 3",
    ]
    assert four["within_reach_count"] == 6
    assert unasked["within_reach"] == []


def test_the_boards_lists_hold_the_pipeline_and_whoever_waits_on_the_user(rpc: Rpc) -> None:
    write(
        [
            person("small-deal", "Sam Small", "relationship: prospect"),
            person("big-deal", "Bea Big", "relationship: client"),
            person("waits", "Wes Waits", "relationship: prospect", "waiting_on_user: true"),
            person("quiet", "Quinn Quiet", "relationship: client"),
            person("vendor-waits", "Vic Vendor", "relationship: vendor", "waiting_on_user: true"),
            Change(
                "companies/acme.md",
                "---\nkind: company\nname: Acme\ndeals:\n"
                "  - {name: Small, stage: negotiating, amount: 100, currency: USD,"
                " people: [people/small-deal]}\n"
                "  - {name: Big, stage: negotiating, amount: 9000, currency: USD,"
                " people: [people/big-deal]}\n"
                "updated: 2026-10-01\n---\n\nUncertainties: none.\n",
            ),
        ],
        by="atlas",
        why="reading",
    )

    pipeline = rpc.call("rolodex.pages", {"tab": "pipeline"})
    waiting = rpc.call("rolodex.pages", {"tab": "waiting"})

    assert paths(pipeline) == ["people/waits.md", "people/big-deal.md", "people/small-deal.md"]
    assert sorted(paths(waiting)) == ["people/vendor-waits.md", "people/waits.md"]


def test_a_long_list_is_answered_at_most_two_hundred_rows_at_a_time(rpc: Rpc) -> None:
    write(
        [person(f"p-{i:03d}", f"Person {i:03d}", "relationship: client") for i in range(205)],
        by="atlas",
        why="reading",
    )

    asked_too_many = rpc.call("rolodex.pages", {"limit": 1000})

    assert len(asked_too_many["pages"]) == 200
    assert asked_too_many["more"] is True
    assert counts(asked_too_many)["all"] == 205
