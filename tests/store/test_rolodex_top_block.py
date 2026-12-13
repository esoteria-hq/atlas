"""A Rolodex page's top block, through its parser and the page store: a bad date is a problem
named by its field, and YAML's type guesses never change its words."""

import pytest

from atlas.store.rolodex_pages import Change, Refused, read, write
from atlas.store.rolodex_top_block import TopBlockProblem, parse_top_block

WORDS = "\n# Priya Shah\n\nVP Sales at Northwind.\n\nUncertainties: none.\n"


def _person(extra: str = "", updated: str = "2026-10-23") -> str:
    return f"---\nkind: person\nname: Priya Shah\n{extra}updated: {updated}\n---\n{WORDS}"


def _company(extra: str) -> str:
    return f"---\nkind: company\nname: Northwind\n{extra}updated: 2026-10-23\n---\n{WORDS}"


@pytest.mark.parametrize(
    ("path", "text", "field"),
    [
        ("people/priya-shah.md", _person("last_touch: 2026-11-31\n"), "last_touch is 2026-11-31"),
        (
            "people/priya-shah.md",
            _person("owes:\n  - {who: user, what: send pricing, due: 2027-02-29, source: chat}\n"),
            r"owes\[0\].due is 2027-02-29",
        ),
        (
            "companies/northwind.md",
            _company("deals:\n  - {name: Pilot, stage: meeting, close: 2026-06-31}\n"),
            r"deals\[0\].close is 2026-06-31",
        ),
    ],
    ids=["last_touch", "an owes's due", "a deal's close"],
)
def test_a_date_the_calendar_doesnt_have_is_refused_naming_its_field(
    path: str, text: str, field: str
) -> None:
    with pytest.raises(Refused, match=rf"{path}: {field}, a date the calendar doesn't have"):
        write([Change(path, text)], by="atlas", why="reading")

    assert read(path) is None


def test_every_such_date_in_a_top_block_is_named() -> None:
    text = _person("last_touch: 2026-11-31\n", updated="2026-02-30")

    with pytest.raises(TopBlockProblem) as problem:
        parse_top_block(text, "people/priya-shah.md")

    assert problem.value.problems == [
        "last_touch is 2026-11-31, a date the calendar doesn't have",
        "updated is 2026-02-30, a date the calendar doesn't have",
    ]


def test_a_time_the_clock_doesnt_have_is_a_problem_too() -> None:
    with pytest.raises(TopBlockProblem, match="last_touch is 2026-11-30 25:00:00, a date"):
        parse_top_block(_person("last_touch: 2026-11-30 25:00:00\n"), "people/priya-shah.md")


def test_a_date_the_calendar_has_is_read_as_before() -> None:
    top = parse_top_block(_person("last_touch: 2024-02-29\n"), "people/priya-shah.md")

    assert str(top.fields["last_touch"]) == "2024-02-29"


def test_words_yaml_would_read_as_a_number_stay_as_written() -> None:
    text = _person("handles: [+14155550100]\ntitle: 007\n")

    write([Change("people/priya-shah.md", text)], by="atlas", why="reading")

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None
    assert page.top.fields["title"] == "007"
    assert page.top.handles == ("+14155550100",)


@pytest.mark.parametrize("name", ["On", "Yes", "1917"])
def test_a_name_yaml_reads_as_another_type_is_refused_saying_to_quote_it(name: str) -> None:
    text = _company("").replace("name: Northwind", f"name: {name}")

    with pytest.raises(Refused, match="name is text: write it in quotes"):
        write([Change("companies/northwind.md", text)], by="atlas", why="reading")


def test_a_crm_record_yaml_reads_as_a_number_is_refused_saying_to_quote_it() -> None:
    crm = "crm: {account: 'hubspot:4412', record: 9981, owner: user}\n"

    with pytest.raises(Refused, match="in quotes"):
        write([Change("people/priya-shah.md", _person(crm))], by="atlas", why="reading")


@pytest.mark.parametrize("amount", [".inf", ".nan", "-.inf"])
def test_an_amount_that_is_no_sum_of_money_is_refused(amount: str) -> None:
    deal = f"deals:\n  - {{name: Pilot, stage: won, amount: {amount}, currency: USD}}\n"

    with pytest.raises(Refused, match=r"deals\[0\].amount is a number"):
        write([Change("companies/northwind.md", _company(deal))], by="atlas", why="reading")


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        (
            "owes:\n  - {who: user, what: reply, source: raw/2026/12/1a26bddffd326454}\n",
            r"owes\[0\]\.source",
        ),
        (
            "left_out: {by: them, source: raw/2026/12/1a26bddffd326454}\n",
            r"left_out\.source",
        ),
    ],
    ids=["owes source", "left_out source"],
)
def test_a_raw_source_without_md_is_refused(extra: str, field: str) -> None:
    with pytest.raises(Refused, match=rf"{field}.*raw/<yyyy>/<mm>/<id>\.md"):
        write([Change("people/priya-shah.md", _person(extra))], by="atlas", why="reading")

    assert read("people/priya-shah.md") is None


def test_a_valid_raw_source_and_a_non_raw_source_are_both_accepted() -> None:
    extra = (
        "left_out: {by: them, source: chat}\n"
        "owes:\n"
        "  - {who: user, what: reply, source: raw/2026/12/1a26bddffd326454.md}\n"
        "  - {who: them, what: confirm, source: chat}\n"
    )

    write([Change("people/priya-shah.md", _person(extra))], by="atlas", why="reading")

    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None
    assert page.top.fields["owes"][0]["source"] == "raw/2026/12/1a26bddffd326454.md"
