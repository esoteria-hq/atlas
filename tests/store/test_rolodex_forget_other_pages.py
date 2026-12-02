"""A forget leaves every page it keeps a page: one whose top block still passes its check, so it
stays in the Rolodex's list, is found by its handles and stays Left out. An overview holding the
forgotten words goes whole, a group left with no member goes as a forgotten page does, and a
forget that would leave a page unreadable is refused before it changes anything."""

import subprocess

import pytest

from atlas import paths
from atlas.store.rolodex_forget import exported_files, forget
from atlas.store.rolodex_forgotten import only_left_out
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import (
    Change,
    Refused,
    commit_all,
    head,
    listed,
    one_change_at_a_time,
    page_for_handle,
    read,
    rebuild_index,
    search,
    write,
)
from atlas.store.rolodex_people import left_out_pages

LEFT_OUT = "left_out: {by: them, source: gm-3, why: asked to stop}\n"
OVERVIEW = (
    "overview:\n  who: VP Sales at Northwind.\n  standing:\n  - move: them\n"
    "    text: {standing}\n  sections:\n    {heading}: Starts in March.\n"
    "  written: 2026-10-23\n  of: 0123456789ab\n"
)


def _person(name: str, handle: str, extra: str = "") -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles: [{handle}]\n{extra}updated: 2026-10-23\n---\n\n"
        f"# {name}\n\n- VP Sales.\n\nUncertainties: none.\n"
    )


def _group(name: str, members: str) -> str:
    return (
        f"---\nkind: group\nname: {name}\nmembers: [{members}]\nupdated: 2026-10-23\n---\n\n"
        f"# {name}\n\nUncertainties: none.\n"
    )


TOM = _person("Tom Reed", "tom@northwind.com")
PRIYA = "people/priya-shah.md"


def _everything_in_git() -> str:
    return subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "log", "--all", "-p", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _forget_tom_beside(priya: str) -> None:
    write([Change("people/tom-reed.md", TOM), Change(PRIYA, priya)], by="atlas", why="reading")
    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")


def test_a_page_whose_overview_names_the_forgotten_person_stays_a_page_and_left_out() -> None:
    overview = OVERVIEW.format(standing="Waiting on Tom Reed to sign the SOW.", heading="Pilot")
    _forget_tom_beside(_person("Priya Shah", "priya@northwind.com", overview + LEFT_OUT))

    page = read(PRIYA)
    assert page is not None and page.top is not None
    assert "overview" not in page.top.fields
    assert page_for_handle("priya@northwind.com") == PRIYA
    assert [found.path for found in listed()] == [PRIYA]
    assert [hit.page.path for hit in search("Priya").hits] == [PRIYA]
    assert [(who.path, who.by) for who in left_out_pages()] == [(PRIYA, "them")]
    assert "Tom Reed" not in _everything_in_git()
    not_left_out = _person("Priya Shah", "priya@northwind.com")
    with pytest.raises(Refused, match="Left out"):
        write([Change(PRIYA, not_left_out, page.version)], by="atlas", why="reading")


def test_an_overview_goes_whole_when_a_section_heading_names_what_is_forgotten() -> None:
    overview = OVERVIEW.format(standing="Waiting on the SOW.", heading="Tom Reed's pilot")
    _forget_tom_beside(_person("Priya Shah", "priya@northwind.com", overview))

    page = read(PRIYA)
    assert page is not None and page.top is not None
    assert "overview" not in page.top.fields
    assert "Tom Reed" not in _everything_in_git()


def test_an_overview_that_says_nothing_forgotten_is_kept() -> None:
    overview = OVERVIEW.format(standing="Waiting on the SOW.", heading="Pilot")
    _forget_tom_beside(_person("Priya Shah", "priya@northwind.com", overview))

    page = read(PRIYA)
    assert page is not None and page.top is not None
    assert page.top.fields["overview"]["standing"] == [
        {"move": "them", "text": "Waiting on the SOW."}
    ]


def test_a_group_left_with_no_member_goes_with_the_forget() -> None:
    write(
        [
            Change("people/tom-reed.md", TOM),
            Change(PRIYA, _person("Priya Shah", "priya@northwind.com")),
            Change("groups/northwind-buyers.md", _group("Northwind buyers", "people/tom-reed")),
            Change(
                "groups/pilot-team.md", _group("Pilot team", "people/tom-reed, people/priya-shah")
            ),
        ],
        by="atlas",
        why="reading",
    )
    index = read("index.md")
    assert index is not None
    lines = (
        "## Groups\n\n- [Northwind buyers](groups/northwind-buyers.md): who signs\n"
        "- [Pilot team](groups/pilot-team.md): who runs the pilot\n"
    )
    write(
        [Change("index.md", index.text.replace("## Groups\n", lines), index.version)],
        by="atlas",
        why="index",
    )

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    assert read("groups/northwind-buyers.md") is None
    assert history("groups/northwind-buyers.md") == []
    assert "groups/northwind-buyers" not in _everything_in_git()
    index = read("index.md")
    assert index is not None and "- [Pilot team](groups/pilot-team.md)" in index.text
    (group,) = listed("group")
    assert (group.path, group.top["members"]) == ("groups/pilot-team.md", ["people/priya-shah"])


def test_what_needs_the_forgotten_words_goes_whole_and_its_page_still_reads() -> None:
    dana = _person(
        "Dana Cho",
        "dana@acme.com",
        "owes:\n  - {who: them, what: Send Tom Reed the SOW, source: chat}\n"
        "  - {who: user, what: Send the price, source: chat}\n"
        "left_out: {by: user, source: chat about Tom Reed, why: Tom Reed said so}\n",
    )
    acme = (
        "---\nkind: company\nname: Acme\ndomains: [acme.com]\n"
        "crm: {account: salesforce, record: Tom Reed, owner: user}\n"
        "deals:\n  - {name: Tom Reed's pilot, stage: meeting}\n"
        "  - {name: Renewal, stage: won, people: [people/tom-reed, people/dana-cho]}\n"
        "updated: 2026-10-23\n---\n\n# Acme\n\nUncertainties: none.\n"
    )
    write(
        [
            Change("people/tom-reed.md", TOM),
            Change("people/dana-cho.md", dana),
            Change("companies/acme.md", acme),
        ],
        by="user",
        why="reading",
        users_word="leave Dana out",
    )

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    person, company = read("people/dana-cho.md"), read("companies/acme.md")
    assert person is not None and person.top is not None
    assert person.top.fields["owes"] == [
        {"who": "user", "what": "Send the price", "source": "chat"}
    ]
    assert person.top.fields["left_out"] == {
        "by": "user",
        "source": "forgotten",
        "why": "forgotten",
    }
    assert company is not None and company.top is not None
    assert "crm" not in company.top.fields
    assert company.top.fields["deals"] == [
        {"name": "Renewal", "stage": "won", "people": ["people/dana-cho"]}
    ]


def test_a_forget_keeps_another_files_carriage_returns() -> None:
    # Fix brief 2026-11-16 (item 3): the forget read files with read_text, which drops "\r", so
    # a note it scrubbed lost every "\r\n" and its version no longer matched git's.
    # A write now keeps `\n` alone; the page holds "\r\n" as a release before that wrote it.
    said = "- VP Sales.\r\n- Tom Reed is out.\r\n- Signs by Friday.\r\n"
    priya = _person("Priya Shah", "priya@northwind.com").replace("- VP Sales.\n", said)
    write([Change("people/tom-reed.md", TOM), Change(PRIYA, priya)], by="atlas", why="reading")
    folder = paths.rolodex_dir()
    (folder / PRIYA).write_bytes(priya.encode("utf-8"))
    with one_change_at_a_time():
        commit_all(folder, by="atlas", why="reading")
    rebuild_index()
    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    page = read(PRIYA)
    assert page is not None
    assert "- VP Sales.\r\n- Signs by Friday.\r\n" in page.text
    kept = subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "rev-parse", f"HEAD:{PRIYA}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert page.version == kept


def test_a_forget_keeps_another_pages_fields_as_written() -> None:
    # Fix brief 2026-11-16 (item 2): another page's top block was read with yaml.safe_load, so
    # `other_names: [007]` came back [7] and `+14155550100` lost its plus.
    extra = "other_names: [007]\ntitle: Tom Reed's deputy\n"
    priya = _person("Priya Shah", "priya@northwind.com, +14155550100", extra)

    _forget_tom_beside(priya)

    page = read(PRIYA)
    assert page is not None and page.top is not None
    assert page.top.fields["handles"] == ["priya@northwind.com", "+14155550100"]
    assert (page.top.fields["other_names"], "title" in page.top.fields) == (["007"], False)
    assert page_for_handle("+14155550100") == PRIYA


BRIGHTWATER = (
    "---\nkind: company\nname: Brightwater\ndomains: [brightwater.example]\nwebsite: null\n"
    "industry: null\nupdated: 2026-10-23\n---\n\n# Brightwater\n\n- Met the user at an expo.\n"
    "- A logistics firm.\n\nUncertainties: none.\n"
)


def test_a_page_the_forget_finds_nothing_on_keeps_its_version_and_its_top_block_as_written() -> (
    None
):
    # Live 2026-11-16: forgetting "expo" wrote every page's top block again: `title: null` and
    # `left_out: null` gone, `handles: [sam@…]` made a list of lines.
    sam = _person("Sam Lee", "sam@verification.example", "title: null\nleft_out: null\n")
    write(
        [Change(PRIYA, sam), Change("companies/brightwater.md", BRIGHTWATER)],
        by="atlas",
        why="reading",
    )
    kept = read(PRIYA)
    assert kept is not None

    forget(lines=["expo"], pages=[], why="the user asked")

    assert read(PRIYA) == kept
    assert read("companies/brightwater.md").text == BRIGHTWATER.replace(  # pyright: ignore[reportOptionalMemberAccess] - Brightwater's page is kept
        "- Met the user at an expo.\n", ""
    )


def test_a_top_blocks_own_words_stay_when_the_user_forgets_such_a_word() -> None:
    priya = _person("Priya Shah", "priya@northwind.com", LEFT_OUT)
    write([Change(PRIYA, priya)], by="atlas", why="reading")

    forget(lines=["person", "them"], pages=[], why="the user asked")

    assert [(who.path, who.by) for who in left_out_pages()] == [(PRIYA, "them")]
    assert page_for_handle("priya@northwind.com") == PRIYA


def test_someone_left_out_stays_so_when_the_word_for_who_left_them_out_goes_with_their_page() -> (
    None
):
    priya = _person("Priya Shah", "priya@northwind.com", LEFT_OUT)
    write([Change(PRIYA, priya)], by="atlas", why="reading")

    assert forget(lines=["them"], pages=[PRIYA], why="the user asked") == 1

    holder = page_for_handle("priya@northwind.com")
    assert holder is not None
    page = read(holder)
    assert page is not None and page.top is not None and only_left_out(page.top, page.text)
    assert [(who.path, who.by) for who in left_out_pages()] == [(holder, "them")]


def test_a_forget_that_would_leave_a_page_unreadable_is_refused_and_forgets_nothing() -> None:
    acme = (
        "---\nkind: company\nname: Acme\n"
        "deals:\n  - {name: Pilot, stage: meeting, amount: 40000, currency: USD}\n"
        "updated: 2026-10-23\n---\n\n# Acme\n\n- Quoted in USD.\n\nUncertainties: none.\n"
    )
    write([Change("companies/acme.md", acme)], by="atlas", why="reading")
    before = (head(), exported_files())

    with pytest.raises(Refused, match=r"companies/acme\.md.*currency"):
        forget(lines=["USD"], pages=[], why="the user asked")

    assert (head(), exported_files()) == before
    assert [found.path for found in listed("company")] == ["companies/acme.md"]


def test_a_page_that_already_failed_its_check_does_not_stop_a_forget() -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")
    left_by_an_older_forget = paths.rolodex_dir() / "groups" / "old-buyers.md"
    left_by_an_older_forget.write_text(
        "---\nkind: group\nname: Old buyers\nmembers: []\nupdated: 2026-10-23\n---\n\n# Old\n",
        encoding="utf-8",
    )

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    assert read("people/tom-reed.md") is None
    assert "Tom Reed" not in _everything_in_git()
