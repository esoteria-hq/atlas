"""The Rolodex's read tools in a chat run, with the scripted model: a phone finds its page however
it is typed, a search with no page holding every word answers with the pages holding some and what
each says there (an email or phone no page holds, with none, though a name beside one keeps them),
a route's step says the line that ties its two pages, and a page that isn't there is said to be
missing, never to have no links or routes."""

from atlas.store.rolodex_pages import Change, write
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import run


def _person(slug: str, body: str = "", extra: str = "") -> Change:
    name = slug.replace("-", " ").title()
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\n{extra}updated: 2026-10-01\n---\n\n# {name}\n\n{body}"
        "\n\nUncertainties: none.\n",
    )


def test_a_phone_finds_its_page_however_it_is_typed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    write([_person("priya-shah", extra='handles: ["+14155550100"]\n')], by="atlas", why="reading")

    found = run(
        fake_openai,
        rpc,
        "Who is 1 415 555 0100?",
        *(("SearchRolodex", {"words": typed}) for typed in ("14155550100", "1 (415) 555-0100")),
    )

    assert [[p["path"] for p in each["pages"]] for each in found] == [["people/priya-shah.md"]] * 2


def test_a_search_no_page_matches_whole_answers_with_what_pages_holding_some_say(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [
            _person("owen-castellano", "Director of Quality at Harwick. Wants burrs caught too."),
            _person("dana-whitcomb", "Procurement manager at Kessler."),
        ],
        by="atlas",
        why="reading",
    )

    [found] = run(
        fake_openai, rpc, "Who wanted burrs caught?", ("SearchRolodex", {"words": "prospect burrs"})
    )

    assert [p["path"] for p in found["pages"]] == ["people/owen-castellano.md"]
    assert "burrs caught" in found["pages"][0]["said"]
    assert "No page holds every word" in found["message"]
    assert "some of them" in found["message"]


def test_a_handle_no_page_holds_finds_no_page_not_strangers_holding_its_pieces(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [
            _person("priya-shah", "Runs the pilot at Acme.", 'handles: ["+14155550100"]\n'),
            _person("raj", "Commercial lead. Wrote once from jo@harwick.io."),
        ],
        by="atlas",
        why="reading",
    )

    unknown, phone, in_text, with_a_name = run(
        fake_openai,
        rpc,
        "Who are these?",
        *(
            ("SearchRolodex", {"words": typed})
            for typed in (
                "nobody@acme.com",
                "+1 650 555 0199",
                "jo@harwick.io",
                "Priya nobody@acme.com pricing",
            )
        ),
    )

    assert [unknown["pages"], phone["pages"]] == [[], []]
    assert [unknown["message"], phone["message"]] == [
        "No page holds 'nobody@acme.com'. Search for the person's name or company instead"
        " (SearchRolodex).",
        "No page holds '+1 650 555 0199'. Search for the person's name or company instead"
        " (SearchRolodex).",
    ]
    assert [p["path"] for p in in_text["pages"]] == ["people/raj.md"]
    assert with_a_name["pages"][0]["path"] == "people/priya-shah.md"
    assert "some of them" in with_a_name["message"]


def test_a_routes_step_says_the_line_that_ties_its_two_pages(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    northwind = (
        "---\nkind: company\nname: Northwind\nupdated: 2026-10-01\n---\n\n# Northwind\n\n"
        "Uncertainties: none.\n"
    )
    write(
        [
            _person(
                "dana",
                "Sat next to [[people/sam-lee]] at the Acme dinner.\n"
                "Introduced the user to [[people/sam]] at SaaStr.",
                "last_touch: 2026-10-01\ncompany: companies/northwind\n",
            ),
            _person("sam"),
            _person("sam-lee"),
            Change("companies/northwind.md", northwind),
            _person("raj", "Buyer.", "company: companies/northwind\n"),
        ],
        by="atlas",
        why="reading",
    )

    to_sam, to_raj = run(
        fake_openai,
        rpc,
        "Who can get me to Sam and Raj?",
        ("FindRolodexRoutes", {"to": "people/sam.md"}),
        ("FindRolodexRoutes", {"to": "people/raj.md"}),
    )

    assert to_sam["routes"][0]["steps"][0]["says"] == (
        "Introduced the user to [[people/sam]] at SaaStr."
    )
    assert [s["says"] for s in to_raj["routes"][0]["steps"]] == [
        "company: companies/northwind",
        "company: companies/northwind",
    ]


def test_a_page_that_isnt_there_is_said_to_be_missing(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    write([_person("dana", extra="last_touch: 2026-10-01\n")], by="atlas", why="reading")

    links, routes = run(
        fake_openai,
        rpc,
        "Who is tied to Sam?",
        ("ListRolodexLinks", {"path": "people/sam.md"}),
        ("FindRolodexRoutes", {"to": "people/sam.md"}),
    )

    for answered in (links, routes):
        assert "people/sam.md isn't in the Rolodex" in answered["error"], answered
