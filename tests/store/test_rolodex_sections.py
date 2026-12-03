"""A Rolodex page's body as the app folds it: each section's markdown word for word, never
rewritten; a page written as prose split where a paragraph opens with a bold label; prose before
any heading "About them"; the page's title left out; the Uncertainties line a section of its own;
a heading inside fenced code never splitting; a heading the page repeats one section holding each
part in page order. The user, 2026-11-07: "inside each dropdown the actual
section, never a summary"."""

from atlas.store.rolodex_sections import Section, sections


def test_each_heading_is_a_section_with_its_markdown_word_for_word() -> None:
    body = (
        "\n# Priya Shah\n\nPriya runs the pilot ([note](../raw/2026/10/gm-1.md)).\n\n"
        "## Deals\n\n- Pilot, negotiating, $30,000.\n\n"
        "Uncertainties: whether Raj still signs off.\n\n"
        "## Touches\n\n- 2026-10-22 — She asked for pricing.\n"
    )

    assert sections(body, "person") == [
        Section("About them", "Priya runs the pilot ([note](../raw/2026/10/gm-1.md))."),
        Section("Deals", "- Pilot, negotiating, $30,000."),
        Section("Touches", "- 2026-10-22 — She asked for pricing."),
        Section("Uncertainties", "Uncertainties: whether Raj still signs off."),
    ]


def test_a_prose_page_splits_where_a_paragraph_opens_with_a_bold_label_kept_whole() -> None:
    # A user's page, live 2026-11-07: one long story of labelled paragraphs.
    body = (
        "Sasha works with you on Atlas.\n\n"
        "**Whose move it is: yours.** He filed another engine ticket on 30 Oct.\n\n"
        "**What changed overnight.** On 1 Nov he moved ESO-101 to Done.\n\n"
        "Earlier: on 26 Oct he ruled in the PR #94 thread.\n"
    )

    assert sections(body, "person") == [
        Section("About them", "Sasha works with you on Atlas."),
        Section(
            "Whose move it is: yours",
            "**Whose move it is: yours.** He filed another engine ticket on 30 Oct.",
        ),
        Section(
            "What changed overnight",
            "**What changed overnight.** On 1 Nov he moved ESO-101 to Done.\n\n"
            "Earlier: on 26 Oct he ruled in the PR #94 thread.",
        ),
    ]


def test_a_companys_opening_prose_is_about_the_company() -> None:
    assert sections("Northwind makes freight software.\n", "company") == [
        Section("About the company", "Northwind makes freight software.")
    ]


def test_a_heading_inside_fenced_code_never_splits_the_section() -> None:
    body = "## Notes\n\n```\n## not a heading\n```\n"

    assert sections(body, "person") == [Section("Notes", "```\n## not a heading\n```")]


def test_the_code_kept_touches_from_mail_and_calendar_is_a_section_too() -> None:
    body = "Met at the kickoff.\n\n## Touches from mail and calendar\n\n- 2026-10-22 · email\n"

    assert [each.heading for each in sections(body, "person")] == [
        "About them",
        "Touches from mail and calendar",
    ]


def test_a_heading_inside_a_longer_fence_never_splits_the_section() -> None:
    body = "Intro\n\n````\n```\n## inside\n```\n````\n\n## After\nx\n"

    assert sections(body, "person") == [
        Section("About them", "Intro\n\n````\n```\n## inside\n```\n````"),
        Section("After", "x"),
    ]


def test_an_uncertainties_paragraph_that_wraps_stays_whole_in_its_section() -> None:
    body = (
        "## Notes\nfoo\n\nUncertainties: whether she moved\n"
        "to London, and whether the deal is live.\n"
    )

    assert sections(body, "person") == [
        Section("Notes", "foo"),
        Section(
            "Uncertainties",
            "Uncertainties: whether she moved\nto London, and whether the deal is live.",
        ),
    ]


def test_two_notes_under_one_label_are_one_section_holding_both_in_page_order() -> None:
    # Northwind's page, tester run 2026-11-25-19-31-15-2497619: two **You said** notes showed as
    # two "You said" sections, each with the newest note's preview.
    body = (
        "Northwind is a customer of the user's.\n\n"
        "**You said** (25 Nov): Sarah Chen blocks the renewal over a discount.\n\n"
        "**Deal.** The renewal is 84k.\n\n"
        "**You said** (26 Nov): their CFO, Dan Ruiz, signs off too.\n\n"
        "Uncertainties: whether the 84k is in dollars or euros.\n"
    )

    assert sections(body, "company") == [
        Section("About the company", "Northwind is a customer of the user's."),
        Section(
            "You said",
            "**You said** (25 Nov): Sarah Chen blocks the renewal over a discount.\n\n"
            "**You said** (26 Nov): their CFO, Dan Ruiz, signs off too.",
        ),
        Section("Deal", "**Deal.** The renewal is 84k."),
        Section("Uncertainties", "Uncertainties: whether the 84k is in dollars or euros."),
    ]


def test_a_repeated_heading_joins_its_first_section_whatever_its_case() -> None:
    body = "## Deals\n\n- Pilot.\n\n## Touches\n\n- Call.\n\n## deals\n\n- Renewal.\n"

    assert sections(body, "person") == [
        Section("Deals", "- Pilot.\n\n- Renewal."),
        Section("Touches", "- Call."),
    ]


def test_an_uncertainties_heading_and_line_are_one_section() -> None:
    body = "## Uncertainties\n\n- Her title.\n\n## Notes\n\nfoo\n\nUncertainties: her budget.\n"

    assert sections(body, "person") == [
        Section("Uncertainties", "- Her title.\n\nUncertainties: her budget."),
        Section("Notes", "foo"),
    ]
