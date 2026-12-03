"""The checks the page writer holds a page's own words to, through the page store's public
functions: every page carries its Uncertainties line, and a quote a page adds is found in the
source note its line cites (.scratch/atlas-memory/spec.md, The Rolodex)."""

from pathlib import Path

import pytest

from atlas.store import rolodex_pages
from atlas.store.rolodex_history import history, undo
from atlas.store.rolodex_pages import (
    RULES,
    Change,
    Refused,
    commit_all,
    first_rules,
    read,
    upgrade_rules,
    write,
)
from atlas.store.rolodex_people import link_crm

TOP = (
    "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\n"
    "updated: 2026-10-30\n---\n"
)


def _page(body: str) -> str:
    return f"{TOP}\n# Priya Shah\n\n{body}"


def _before_the_rule(path: str, text: str) -> None:
    """A page as a folder kept it before every page carried an Uncertainties line."""
    folder = rolodex_pages.ensure_folder()
    with rolodex_pages.one_change_at_a_time():
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8", newline="\n")
        commit_all(folder, by="atlas", why="an older reading")


def test_a_page_without_its_uncertainties_line_is_refused_with_its_shape() -> None:
    with pytest.raises(Refused) as refused:
        write([Change("people/priya-shah.md", _page("VP Sales.\n"))], by="atlas", why="reading")

    assert "Uncertainties: <what is unsure, and why>" in str(refused.value)
    assert read("people/priya-shah.md") is None


def test_a_new_page_of_only_its_top_block_is_refused_too() -> None:
    with pytest.raises(Refused, match="Uncertainties"):
        write([Change("people/priya-shah.md", TOP)], by="atlas", why="reading")


def test_a_page_with_its_uncertainties_line_is_written() -> None:
    text = _page("VP Sales.\n\nUncertainties: whether she still runs the pilot.\n")

    write([Change("people/priya-shah.md", text)], by="atlas", why="reading")

    page = read("people/priya-shah.md")
    assert page is not None and page.text == text


def test_an_uncertainties_line_with_nothing_after_it_is_refused() -> None:
    with pytest.raises(Refused, match="Uncertainties"):
        write(
            [Change("people/priya-shah.md", _page("VP Sales.\n\nUncertainties:\n"))],
            by="atlas",
            why="reading",
        )


def test_an_uncertainties_line_inside_the_touches_section_does_not_count() -> None:
    text = _page(
        "VP Sales.\n\n## Touches from mail and calendar\n\n- 3 Oct: pilot\nUncertainties: none.\n"
    )

    with pytest.raises(Refused, match="Uncertainties"):
        write([Change("people/priya-shah.md", text)], by="atlas", why="reading")


def test_a_page_from_before_the_rule_stays_readable_and_takes_code_changes() -> None:
    old = _page("VP Sales.\n")
    _before_the_rule("people/priya-shah.md", old)

    page = read("people/priya-shah.md")
    assert page is not None and page.text == old and page.top is not None
    assert [p.path for p in rolodex_pages.listed("person")] == ["people/priya-shah.md"]
    assert link_crm(
        "people/priya-shah.md",
        {"account": "hubspot:1", "record": "contact:9", "owner": "user"},
        why="CRM link",
    )


def test_a_page_from_before_the_rule_needs_the_line_once_its_words_change() -> None:
    _before_the_rule("people/priya-shah.md", _page("VP Sales.\n"))
    version = read("people/priya-shah.md").version  # pyright: ignore[reportOptionalMemberAccess] - the page was written above

    with pytest.raises(Refused, match="Uncertainties"):
        write(
            [Change("people/priya-shah.md", _page("VP Sales, Northwind.\n"), version)],
            by="atlas",
            why="reading",
        )
    write(
        [
            Change(
                "people/priya-shah.md",
                _page("VP Sales, Northwind.\n\nUncertainties: none.\n"),
                version,
            )
        ],
        by="atlas",
        why="reading",
    )


def test_an_undo_puts_back_a_page_from_before_the_rule() -> None:
    old = _page("VP Sales.\n")
    _before_the_rule("people/priya-shah.md", old)
    version = read("people/priya-shah.md").version  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    write(
        [Change("people/priya-shah.md", _page("VP Sales.\n\nUncertainties: none.\n"), version)],
        by="atlas",
        why="reading",
    )

    undo(history("people/priya-shah.md")[0].id, by="user", why="undo")

    assert read("people/priya-shah.md").text == old  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


NOTE = "raw/2026/10/gm-18c2.md"
SAID = (
    "# Email from Priya Shah, 3 Oct 2026\n\nid: gm-18c2\n\n"
    "> We’ll sign the pilot\n> by Friday, once legal is happy!\n"
)


def _quoting(line: str) -> str:
    return _page(f"{line}\n\nUncertainties: none.\n")


def test_a_quote_found_in_the_note_its_line_cites_is_written() -> None:
    page = _quoting(f"- 3 Oct: “we'll sign the pilot by   Friday.” ([note](../{NOTE}))")

    write([Change(NOTE, SAID), Change("people/priya-shah.md", page)], by="atlas", why="reading")

    assert read("people/priya-shah.md").text == page  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def test_a_quote_missing_from_the_note_its_line_cites_is_refused() -> None:
    page = _quoting(f'- 3 Oct: "We\'ll sign the whole year by Friday" ([note]({NOTE}))')

    with pytest.raises(Refused) as refused:
        write([Change(NOTE, SAID), Change("people/priya-shah.md", page)], by="atlas", why="reading")

    said = str(refused.value)
    assert "We'll sign the whole year by Friday" in said and NOTE in said
    assert read("people/priya-shah.md") is None and read(NOTE) is None


def test_a_quote_is_checked_against_a_note_written_before() -> None:
    write([Change(NOTE, SAID)], by="atlas", why="reading")

    with pytest.raises(Refused, match="once legal signs"):
        write(
            [Change("people/priya-shah.md", _quoting(f'Said "once legal signs" ({NOTE}).'))],
            by="atlas",
            why="reading",
        )
    write(
        [Change("people/priya-shah.md", _quoting(f'Said "once legal is happy" ({NOTE}).'))],
        by="atlas",
        why="reading",
    )


def test_a_quote_citing_a_note_the_rolodex_lacks_is_refused() -> None:
    page = _quoting(f'Said "once legal is happy" ([note]({NOTE})).')

    with pytest.raises(Refused, match="write that source note"):
        write([Change("people/priya-shah.md", page)], by="atlas", why="reading")


def test_a_quote_cut_short_with_an_ellipsis_keeps_its_parts_in_order() -> None:
    write([Change(NOTE, SAID)], by="atlas", why="reading")
    out_of_order = _quoting(f'"once legal is happy … we\'ll sign the pilot" ({NOTE})')

    with pytest.raises(Refused, match="isn't in"):
        write([Change("people/priya-shah.md", out_of_order)], by="atlas", why="reading")
    write(
        [
            Change(
                "people/priya-shah.md",
                _quoting(f'"We\'ll sign the pilot ... once legal is happy" ({NOTE})'),
            )
        ],
        by="atlas",
        why="reading",
    )


def test_a_quote_on_a_line_citing_two_notes_is_in_either() -> None:
    other = "raw/2026/10/gm-18c3.md"
    write([Change(NOTE, SAID), Change(other, "# Meeting\n\nNo words.\n")], by="atlas", why="r")

    write(
        [
            Change(
                "people/priya-shah.md",
                _quoting(f'"once legal is happy" ([a]({other}), [b]({NOTE}))'),
            )
        ],
        by="atlas",
        why="reading",
    )


@pytest.mark.parametrize(
    "cited",
    [f"(`{NOTE}`)", "[[raw/2026/10/gm-18c2]]", "(raw/2026/10/gm-18c2)"],
    ids=["in backticks", "as a wiki link", "without .md"],
)
def test_a_made_up_quote_is_refused_however_its_line_cites_the_note(cited: str) -> None:
    write([Change(NOTE, SAID)], by="atlas", why="reading")

    with pytest.raises(Refused, match="We will never sign"):
        write(
            [Change("people/priya-shah.md", _quoting(f'- "We will never sign" {cited}'))],
            by="atlas",
            why="reading",
        )


@pytest.mark.parametrize(
    ("said", "line"),
    [
        (SAID, '"We\'ll sign the pilot […] once legal is happy"'),
        (SAID, '"We\'ll sign the pilot [...] once legal is happy"'),
        (SAID.replace("the pilot", "the **pilot**"), '"We\'ll sign the pilot by Friday"'),
        (SAID.replace("legal is", "state‑of‑the‑art legal is"), '"state-of-the-art legal"'),
        (SAID, '"_We\'ll sign the pilot_"'),
        (SAID, 'The 27" monitor: "We\'ll sign the pilot"'),
    ],
    ids=[
        "words left out as a bracketed ellipsis",
        "words left out as bracketed dots",
        "a note in bold",
        "a note with a non-breaking hyphen",
        "a quote in italics",
        "an inch mark before it",
    ],
)
def test_a_quote_the_note_holds_is_written_however_either_marks_it(said: str, line: str) -> None:
    write([Change(NOTE, said)], by="atlas", why="reading")

    write(
        [Change("people/priya-shah.md", _quoting(f"- {line} ([note]({NOTE}))"))],
        by="atlas",
        why="reading",
    )


@pytest.mark.parametrize(
    "line",
    ["**Uncertainties**: none.", "- Uncertainties: none.", "* **Uncertainties:** her title."],
)
def test_an_uncertainties_line_in_markdown_of_its_own_counts(line: str) -> None:
    write([Change("people/priya-shah.md", _page(f"VP Sales.\n\n{line}\n"))], by="a", why="r")


def test_an_uncertainties_line_inside_a_code_block_does_not_count() -> None:
    text = _page("VP Sales.\n\n```\nUncertainties: none.\n```\n")

    with pytest.raises(Refused, match="Uncertainties"):
        write([Change("people/priya-shah.md", text)], by="atlas", why="reading")


def test_a_quote_a_page_already_held_is_not_checked_again() -> None:
    old = _page(f'Said "we will pay double" ({NOTE}).\n\nUncertainties: none.\n')
    _before_the_rule(NOTE, SAID)
    _before_the_rule("people/priya-shah.md", old)
    version = read("people/priya-shah.md").version  # pyright: ignore[reportOptionalMemberAccess] - the page was written above

    write(
        [
            Change(
                "people/priya-shah.md",
                old.replace("Uncertainties: none.", "Uncertainties: her title."),
                version,
            )
        ],
        by="atlas",
        why="reading",
    )


def test_a_folder_holding_the_rules_shipped_before_gets_groups_uncertainties_and_quotes() -> None:
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-10-24.md"
    shipped = fixture.read_text(encoding="utf-8")
    _before_the_rule(RULES, shipped)

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "`groups/<slug>.md`" in rules.text
    assert "`Uncertainties: <what is unsure, and why>`" in rules.text
    assert "Code checks each quote a change adds" in rules.text


def test_a_folder_holding_the_rules_shipped_before_notes_gets_how_a_reading_treats_them() -> None:
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-10-30.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "## Rolodex notes" in rules.text
    assert "Settle every note with `SettleRolodexNote`" in rules.text


def test_a_folder_holding_the_rules_shipped_before_the_tools_were_renamed_names_them_now() -> None:
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-10-31.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "each added with `UpdateRolodex`'s log action" in rules.text
    assert "rolodex_log" not in rules.text and "rolodex_note_settle" not in rules.text


def test_a_folder_holding_the_rules_shipped_before_names_and_relationships_were_said() -> None:
    """Live 2026-11-03 research collaborators were filed as Partners, and people named in their
    threads kept their address for a name."""
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-11-03.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "their address is never their name unless no source names them" in rules.text
    assert "a research collaborator" in rules.text


def test_a_folder_holding_the_rules_shipped_before_notes_kept_where_in_a_top_block_gets_it() -> (
    None
):
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-11-02.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "Its top block, between two `---` lines, says where the item lives" in rules.text
    assert "say a top block's value\nthere in words, never as its code" in rules.text


def test_a_folder_holding_the_rules_shipped_before_own_addresses_gets_the_own_heading() -> None:
    """Live 2026-11-07 the reading ruled the user's second address theirs only in words, so it was
    read again every hour and the first fill never finished."""
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-11-07.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "`## [<when>] own | <address>: <why>`" in rules.text


def test_a_folder_holding_the_rules_shipped_before_deal_and_topic_pages_gets_them() -> None:
    fixture = Path(__file__).parent / "fixtures" / "rolodex_rules_shipped_2026-11-26.md"
    _before_the_rule(RULES, fixture.read_text(encoding="utf-8"))

    assert upgrade_rules() is True

    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert "A deal gets a page of its own only once it has a story" in rules.text
    assert "A topic gets a page only when it is work that involves two or more people" in rules.text


@pytest.mark.parametrize(
    "mark", ["**You said**", "**You said:**", "**You said (5 Nov)**:", "__You said__"]
)
def test_a_line_citing_a_glance_is_never_the_users_word_however_it_is_marked(mark: str) -> None:
    note = "raw/2026/11/glance-4f2a.md"
    seen = "---\nwhere: glance g-1\n---\n\nHer LinkedIn page: VP Sales at Northwind.\n"
    said = f"- {mark} she is VP Sales at Northwind ([note](../{note})).\n\nUncertainties: none.\n"

    with pytest.raises(Refused, match="never the user's word"):
        write(
            [Change(note, seen), Change("people/priya-shah.md", _page(said))],
            by="atlas",
            why="reading",
        )
