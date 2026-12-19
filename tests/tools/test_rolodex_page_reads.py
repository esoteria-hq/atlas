"""The Rolodex's read tools in a chat run, with the scripted model."""

from atlas import paths
from atlas.store import rolodex_log
from atlas.store.rolodex_pages import Change, ensure_folder, read, write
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


def _long_company(slug: str, entries: int = 700) -> tuple[Change, list[str]]:
    body_lines = [
        f"- entry-{n:04d}: Detailed update about the {slug} account milestone {n}."
        for n in range(1, entries + 1)
    ]
    text = (
        f"---\nkind: company\nname: {slug.title()}\nupdated: 2026-10-01\n---\n\n"
        f"# {slug.title()}\n\n" + "\n".join(body_lines) + "\n\nUncertainties: none.\n"
    )
    return Change(f"companies/{slug}.md", text), text.splitlines()


def test_default_full_read_on_short_page_includes_total_lines_and_version(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write([_person("priya-shah", "Runs the Northwind pilot.")], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None

    (got,) = run(
        fake_openai,
        rpc,
        "Read Priya's page",
        ("ReadRolodexFile", {"path": "people/priya-shah.md"}),
    )

    assert got["path"] == "people/priya-shah.md"
    assert got["version"] == page.version
    assert got["text"] == page.text
    assert got["total_lines"] == len(page.text.splitlines())
    assert got["message"] == "Read people/priya-shah.md."


def test_default_full_read_on_long_page_truncates_and_hints_at_pagination(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    change, all_lines = _long_company("esoteria", entries=700)
    assert change.text is not None and len(change.text) > 32_000
    write([change], by="atlas", why="reading")
    page = read("companies/esoteria.md")
    assert page is not None

    (got,) = run(
        fake_openai,
        rpc,
        "Read Esoteria's page",
        ("ReadRolodexFile", {"path": "companies/esoteria.md"}),
    )

    assert got["version"] == page.version
    assert got["total_lines"] == len(all_lines)
    assert "left out here" in got["text"]
    assert "note" in got
    assert "start_line" in got["message"] and "end_line" in got["message"]
    assert "ReadRolodexFile" in got["message"]


def test_paginated_reads_return_exact_middle_lines_and_has_more_flags(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    change, all_lines = _long_company("esoteria", entries=700)
    total = len(all_lines)
    write([change], by="atlas", why="reading")
    page = read("companies/esoteria.md")
    assert page is not None

    middle, from_start, to_end, clamped = run(
        fake_openai,
        rpc,
        "Paginate Esoteria",
        ("ReadRolodexFile", {"path": "companies/esoteria.md", "start_line": 420, "end_line": 440}),
        ("ReadRolodexFile", {"path": "companies/esoteria.md", "end_line": 12}),
        ("ReadRolodexFile", {"path": "companies/esoteria.md", "start_line": total - 5}),
        (
            "ReadRolodexFile",
            {"path": "companies/esoteria.md", "start_line": total - 2, "end_line": total + 50},
        ),
    )

    assert middle["version"] == page.version
    assert middle["total_lines"] == total
    assert (middle["start_line"], middle["end_line"]) == (420, 440)
    assert middle["has_more"] is True
    assert "truncated" not in middle
    assert middle["text"] == "\n".join(all_lines[419:440])
    assert f"420-440 of {total}" in middle["message"]
    assert "start_line=441" in middle["message"]

    assert (from_start["start_line"], from_start["end_line"]) == (1, 12)
    assert from_start["has_more"] is True
    assert from_start["text"] == "\n".join(all_lines[:12])
    assert "start_line=13" in from_start["message"]

    assert (to_end["start_line"], to_end["end_line"]) == (total - 5, total)
    assert to_end["has_more"] is False
    assert to_end["text"] == "\n".join(all_lines[total - 6 : total])
    assert "start_line=" not in to_end["message"]

    assert (clamped["start_line"], clamped["end_line"]) == (total - 2, total)
    assert clamped["has_more"] is False
    assert clamped["text"] == "\n".join(all_lines[total - 3 : total])


def test_oversized_paginated_slice_respects_char_limit_and_marks_truncated(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    change, all_lines = _long_company("esoteria", entries=700)
    total = len(all_lines)
    write([change], by="atlas", why="reading")

    (got,) = run(
        fake_openai,
        rpc,
        "Read huge slice of Esoteria",
        ("ReadRolodexFile", {"path": "companies/esoteria.md", "start_line": 1, "end_line": total}),
    )

    assert got["truncated"] is True
    assert got["has_more"] is False
    assert (got["start_line"], got["end_line"], got["total_lines"]) == (1, total, total)
    assert "smaller line range" in got["message"]


def test_invalid_line_ranges_fail_cleanly_with_helpful_errors(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write([_person("priya-shah", "Line one.\nLine two.")], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None
    total = len(page.text.splitlines())

    zero_start, neg_end, reversed_range, past_end, bool_start, bad_str = run(
        fake_openai,
        rpc,
        "Read bad ranges",
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "start_line": 0}),
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "end_line": -2}),
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "start_line": 5, "end_line": 3}),
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "start_line": total + 1}),
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "start_line": True}),
        ("ReadRolodexFile", {"path": "people/priya-shah.md", "end_line": "abc"}),
    )

    assert "start_line must be at least 1" in zero_start["error"]
    assert "end_line must be at least 1" in neg_end["error"]
    assert "end_line (3) must be greater than or equal to start_line (5)" in reversed_range["error"]
    assert past_end["error"] == (
        f"start_line {total + 1} is past the end of people/priya-shah.md ({total} lines)."
    )
    assert "start_line must be an integer >= 1" in bool_start["error"]
    assert "end_line must be an integer >= 1" in bad_str["error"]


def test_empty_file_reads_cleanly_with_and_without_line_range(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    ensure_folder()
    empty = paths.rolodex_dir() / "raw" / "2026" / "10" / "empty.md"
    empty.parent.mkdir(parents=True, exist_ok=True)
    empty.write_text("", encoding="utf-8")
    page = read("raw/2026/10/empty.md")
    assert page is not None

    whole, ranged = run(
        fake_openai,
        rpc,
        "Read empty note",
        ("ReadRolodexFile", {"path": "raw/2026/10/empty.md"}),
        ("ReadRolodexFile", {"path": "raw/2026/10/empty.md", "start_line": 1, "end_line": 10}),
    )

    assert (whole["text"], whole["total_lines"], whole["version"]) == ("", 0, page.version)
    assert (ranged["text"], ranged["total_lines"], ranged["has_more"], ranged["version"]) == (
        "",
        0,
        False,
        page.version,
    )
    assert "empty" in ranged["message"]


def test_log_md_supports_explicit_line_range_and_preserves_default_newest_headings(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    ensure_folder()
    for n in range(1, 6):
        rolodex_log.add("reading", f"logged item {n}", at=f"2026-11-0{n} 09:00")
    page = read("log.md")
    assert page is not None
    all_lines = page.text.splitlines()

    default_read, ranged = run(
        fake_openai,
        rpc,
        "Read log.md",
        ("ReadRolodexFile", {"path": "log.md"}),
        ("ReadRolodexFile", {"path": "log.md", "start_line": 1, "end_line": 3}),
    )

    assert "of log.md's 5 headings" in default_read["message"]
    assert ranged["version"] == page.version
    assert (ranged["start_line"], ranged["end_line"], ranged["total_lines"]) == (
        1,
        3,
        len(all_lines),
    )
    assert ranged["has_more"] is (len(all_lines) > 3)
    assert ranged["text"] == "\n".join(all_lines[:3])
