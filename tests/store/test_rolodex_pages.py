"""The Rolodex's pages through the page store's public functions: what a write keeps, and every
guardrail code holds (the top block, one handle one page, no stale writes, one commit a change)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import rolodex_page_index, rolodex_pages
from atlas.store.rolodex_history import history, undo
from atlas.store.rolodex_pages import (
    INDEX,
    RULES,
    Change,
    Refused,
    first_rules,
    links,
    listed,
    page_for_handle,
    read,
    search,
    ties,
    upgrade_rules,
    version_of,
    write,
)
from atlas.store.rolodex_rules_shipped import SHIPPED_BEFORE

PRIYA = """---
kind: person
name: Priya Shah
handles: [Priya@Northwind.com]
company: companies/northwind
relationship: client
updated: 2026-10-23
---

# Priya Shah

VP Sales at [[companies/northwind]].

Uncertainties: none.
"""


def test_a_new_page_is_kept_and_its_change_is_one_commit() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    page = read("people/priya-shah.md")
    assert page is not None
    assert page.text == PRIYA
    assert page.top is not None and page.top.name == "Priya Shah"
    assert [(c.by, c.why, c.paths) for c in history("people/priya-shah.md")] == [
        ("atlas", "reading", ("people/priya-shah.md",))
    ]


def test_a_page_written_and_written_again_reads_back_as_written_and_history_keeps_it() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    again = PRIYA.replace("VP Sales", "Head of Sales")
    write([Change("people/priya-shah.md", again, version_of(PRIYA))], by="atlas", why="reading")

    page = read("people/priya-shah.md")
    assert page is not None
    assert page.text == again
    assert page.top is not None and page.top.name == "Priya Shah"
    kept = rolodex_pages.git(paths.rolodex_dir(), "rev-parse", "HEAD:people/priya-shah.md")
    assert kept.strip() == page.version == version_of(again)


def test_a_file_holding_carriage_returns_reads_back_as_written_and_its_change_undoes() -> None:
    note = "raw/2026/10/gm-1.md"
    text = "From: Priya\r\nWe'll sign by Friday.\r\n"
    commit = _as_an_older_release_wrote({note: text, "people/priya-shah.md": PRIYA})

    page = read(note)
    assert page is not None and page.text == text
    kept = rolodex_pages.git(paths.rolodex_dir(), "rev-parse", f"HEAD:{note}").strip()
    assert page.version == kept

    undo(commit, by="user", why="Undone", users_word="Undone")

    assert read(note) is None and read("people/priya-shah.md") is None


def _as_an_older_release_wrote(files: dict[str, str]) -> str:
    folder = rolodex_pages.ensure_folder()
    for path, text in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(text.encode("utf-8"))
    with rolodex_pages.one_change_at_a_time():
        commit = rolodex_pages.commit_all(folder, by="atlas", why="reading")
    rolodex_pages.rebuild_index()
    return commit


def test_a_change_commits_whatever_the_engines_environment_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setenv("GIT_DIR", "/nowhere")

    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    assert [c.why for c in history("people/priya-shah.md")] == ["reading"]


def test_a_write_naming_an_old_version_is_refused() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    first = read("people/priya-shah.md")
    assert first is not None
    write(
        [Change("people/priya-shah.md", PRIYA + "\nMet 3 Oct.\n", first.version)],
        by="atlas",
        why="reading",
    )

    with pytest.raises(Refused, match="changed since"):
        write(
            [Change("people/priya-shah.md", PRIYA + "\nOther.\n", first.version)],
            by="atlas",
            why="chat",
        )


def test_a_new_page_where_one_exists_is_refused() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    with pytest.raises(Refused, match="already"):
        write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")


def _priya(**top: str) -> str:
    extra = "".join(f"{key}: {value}\n" for key, value in top.items())
    return PRIYA.replace("updated: 2026-10-23\n", f"{extra}updated: 2026-10-23\n")


def test_a_top_block_that_fails_its_check_is_refused_with_every_problem() -> None:
    bad = _priya(relationship_note="x").replace("relationship: client", "relationship: friend")

    with pytest.raises(Refused) as refused:
        write([Change("people/priya-shah.md", bad)], by="atlas", why="reading")

    assert "unknown field 'relationship_note'" in str(refused.value)
    assert "relationship must be one of" in str(refused.value)
    assert read("people/priya-shah.md") is None


def test_a_deal_amount_without_its_currency_is_refused() -> None:
    company = (
        "---\nkind: company\nname: Northwind\nupdated: 2026-10-23\n"
        "deals:\n  - {name: Pilot, stage: negotiating, amount: 30000}\n---\n"
    )

    with pytest.raises(Refused, match="needs its currency"):
        write([Change("companies/northwind.md", company)], by="atlas", why="reading")


def test_a_handle_already_on_another_page_is_refused_unless_the_change_moves_it() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    twin = PRIYA.replace("Priya Shah", "P. Shah").replace("Priya@", "priya@")

    with pytest.raises(Refused, match="already on people/priya-shah.md"):
        write([Change("people/p-shah.md", twin)], by="atlas", why="reading")

    old = read("people/priya-shah.md")
    assert old is not None
    write(
        [Change("people/priya-shah.md", None, old.version), Change("people/p-shah.md", twin)],
        by="atlas",
        why="merge",
    )
    assert read("people/priya-shah.md") is None


def test_left_out_and_labels_change_only_on_the_users_word() -> None:
    left_out = _priya(left_out="{by: them, source: raw/2026/10/gm-1.md}")
    write([Change("people/priya-shah.md", left_out)], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None and page.top is not None and page.top.left_out == "them"

    with pytest.raises(Refused, match="only the user's own words"):
        write([Change("people/priya-shah.md", PRIYA, page.version)], by="atlas", why="lint")
    with pytest.raises(Refused, match="labels are the user's own"):
        write(
            [
                Change(
                    "people/priya-shah.md",
                    left_out.replace("kind:", "labels: [VIP]\nkind:"),
                    page.version,
                )
            ],
            by="atlas",
            why="reading",
        )

    commit = write(
        [Change("people/priya-shah.md", PRIYA, page.version)],
        by="user",
        why="Priya can be written to again",
        users_word="you can email Priya again",
    )
    assert history("people/priya-shah.md")[0] == commit
    assert commit.users_word == "you can email Priya again"


@pytest.mark.parametrize(
    "changed",
    [
        "{by: them, source: raw/2026/10/gm-1.md, why: they asked for fewer emails}",
        "{by: them, source: raw/2026/10/gm-2.md, why: they asked not to be written to}",
    ],
    ids=["its why", "its source"],
)
def test_why_someone_is_left_out_changes_only_on_the_users_word(changed: str) -> None:
    why = "{by: them, source: raw/2026/10/gm-1.md, why: they asked not to be written to}"
    write([Change("people/priya-shah.md", _priya(left_out=why))], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None

    with pytest.raises(Refused, match="only the user's own words"):
        write(
            [Change("people/priya-shah.md", _priya(left_out=changed), page.version)],
            by="atlas",
            why="lint",
        )

    write(
        [Change("people/priya-shah.md", _priya(left_out=changed), page.version)],
        by="user",
        why="Why Priya is Left out",
        users_word="she asked for fewer emails",
    )


def test_undo_puts_a_change_back_unless_a_later_change_touched_the_same_file() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    first = read("people/priya-shah.md")
    assert first is not None
    moved = write(
        [Change("people/priya-shah.md", PRIYA.replace("client", "prospect"), first.version)],
        by="atlas",
        why="reading",
    )

    undone = undo(moved.id, by="user", why="undo")

    page = read("people/priya-shah.md")
    assert page is not None and page.text == PRIYA
    assert undone.paths == ("people/priya-shah.md",)
    with pytest.raises(Refused, match="changed after"):
        undo(moved.id, by="user", why="undo again")


SAM = """---
kind: person
name: Sam Cole
handles: [sam@acme.com]
updated: 2026-10-23
---

# Sam Cole

IT lead at Acme.

Uncertainties: none.
"""
INDEXED = """# Rolodex

## People

- [Priya Shah](people/priya-shah.md): VP Sales at Northwind, with [[people/sam-cole]] (2026-10-23)
- [Sam Cole](people/sam-cole.md): IT lead at Acme (2026-10-23)

## Companies

## Groups
"""


def _index() -> str:
    page = read(INDEX)
    assert page is not None
    return page.text


def _indexed_rolodex() -> None:
    rolodex_pages.ensure_folder()
    index = read(INDEX)
    assert index is not None
    write(
        [
            Change("people/priya-shah.md", PRIYA),
            Change("people/sam-cole.md", SAM),
            Change(INDEX, INDEXED, index.version),
        ],
        by="atlas",
        why="reading",
    )


def test_a_delete_takes_the_pages_line_out_of_the_index_in_the_same_change() -> None:
    _indexed_rolodex()
    sam = read("people/sam-cole.md")
    assert sam is not None

    deleted = write(
        [Change("people/sam-cole.md", None, sam.version)], by="user", why="the user's ask"
    )

    assert "Sam Cole](people/sam-cole.md)" not in _index()
    assert "- [Priya Shah](people/priya-shah.md)" in _index()
    assert set(deleted.paths) == {"people/sam-cole.md", INDEX}

    undo(deleted.id, by="user", why="undo")

    assert _index() == INDEXED
    assert read("people/sam-cole.md") is not None


def test_a_delete_whose_change_writes_the_index_too_leaves_no_line_for_the_page() -> None:
    _indexed_rolodex()
    sam, index = read("people/sam-cole.md"), read(INDEX)
    assert sam is not None and index is not None
    rewritten = INDEXED.replace("## Groups\n", "## Groups\n\n- [Ops](groups/ops.md): ops\n")

    write(
        [Change("people/sam-cole.md", None, sam.version), Change(INDEX, rewritten, index.version)],
        by="atlas",
        why="the user's ask",
    )

    assert _index() == rewritten.replace(
        "- [Sam Cole](people/sam-cole.md): IT lead at Acme (2026-10-23)\n", ""
    )


def test_a_delete_takes_the_pages_whole_line_and_no_line_that_only_holds_its_path() -> None:
    _indexed_rolodex()
    sam, index = read("people/sam-cole.md"), read(INDEX)
    assert sam is not None and index is not None
    others = (
        "- Dana Reyes: https://example.com/people/sam-cole profile\n"
        "- Lee Park: my-people/sam-cole notes\n"
    )
    listed = INDEXED.replace(
        "IT lead at Acme (2026-10-23)\n",
        "IT lead at Acme (2026-10-23)\n  and runs its pilot\n" + others,
    )
    write([Change(INDEX, listed, index.version)], by="atlas", why="reading")

    write([Change("people/sam-cole.md", None, sam.version)], by="user", why="the user's ask")

    assert _index() == INDEXED.replace(
        "- [Sam Cole](people/sam-cole.md): IT lead at Acme (2026-10-23)\n", others
    )


def test_the_index_is_found_again_from_the_files_alone() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    assert [hit.page.path for hit in search("northwind vp").hits] == ["people/priya-shah.md"]
    assert page_for_handle("PRIYA@northwind.com") == "people/priya-shah.md"
    assert links("people/priya-shah.md") == (["companies/northwind.md"], [])
    assert ties() == {
        "people/priya-shah.md": {"companies/northwind.md"},
        "companies/northwind.md": {"people/priya-shah.md"},
    }

    paths.rolodex_index().unlink()

    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]
    assert page_for_handle("priya@northwind.com") == "people/priya-shah.md"


@pytest.mark.parametrize("damage", ["cut short", "overwritten"])
def test_a_damaged_index_is_thrown_away_and_found_again_from_the_files(damage: str) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    index = paths.rolodex_index()
    data = index.read_bytes()
    index.write_bytes(data[: len(data) // 2] if damage == "cut short" else b"not a database" * 99)

    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]
    assert page_for_handle("priya@northwind.com") == "people/priya-shah.md"
    assert [hit.page.path for hit in search("northwind").hits] == ["people/priya-shah.md"]


def test_a_file_that_isnt_utf8_is_left_out_and_every_other_page_still_reads() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    folder = paths.rolodex_dir()
    (folder / "people/zoe.md").write_bytes(
        "---\nkind: person\nname: Zo\xeb\nupdated: 2026-11-07\n---\n\nbody\n".encode("latin-1")
    )
    with rolodex_pages.one_change_at_a_time():
        rolodex_pages.commit_all(folder, by="atlas", why="a file from elsewhere")

    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]
    assert page_for_handle("priya@northwind.com") == "people/priya-shah.md"


def test_only_rolodex_files_can_be_written() -> None:
    with pytest.raises(Refused, match="is not a Rolodex file"):
        write([Change("../config.yaml", "x")], by="atlas", why="reading")
    with pytest.raises(Refused, match="is not a Rolodex file"):
        write([Change("people/Priya Shah.md", PRIYA)], by="atlas", why="reading")


def test_a_write_that_changes_nothing_is_refused_as_such() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None

    with pytest.raises(Refused, match="nothing changed"):
        write([Change("people/priya-shah.md", PRIYA, page.version)], by="atlas", why="again")


def test_a_left_out_persons_handle_never_leaves_left_out_without_the_users_word() -> None:
    left_out = _priya(left_out="{by: them, source: raw/2026/10/gm-1.md}")
    write([Change("people/priya-shah.md", left_out)], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None
    twin = PRIYA.replace("Priya Shah", "P. Shah").replace("Priya@", "priya@")
    kept_out = twin.replace(
        "updated:", "left_out: {by: them, source: raw/2026/10/gm-1.md}\nupdated:"
    )
    without = left_out.replace("handles: [Priya@Northwind.com]\n", "")

    with pytest.raises(Refused, match="Left out"):
        write(
            [
                Change("people/priya-shah.md", without, page.version),
                Change("people/p-shah.md", twin),
            ],
            by="atlas",
            why="lint",
        )
    write(
        [Change("people/priya-shah.md", None, page.version), Change("people/p-shah.md", kept_out)],
        by="atlas",
        why="merge",
    )
    merged = read("people/p-shah.md")
    assert merged is not None and merged.top is not None and merged.top.left_out == "them"


TOUCHES = (
    "## Touches from mail and calendar\n\n"
    "- 2026-10-22 · email · “Pricing” · 3 messages, last from Priya Shah · dana@example.com\n"
)


def test_the_touches_section_is_codes_a_page_written_keeps_the_one_code_kept() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    first = read("people/priya-shah.md")
    assert first is not None
    write(
        [Change("people/priya-shah.md", PRIYA + "\n" + TOUCHES, first.version)],
        by="atlas",
        why="touches",
        touches=True,
    )
    kept = read("people/priya-shah.md")
    assert kept is not None and kept.text.endswith(TOUCHES)

    written = (
        PRIYA
        + "\nAsked for a discount.\n\n## Touches from mail and calendar\n\n- 2020-01-01 · made up\n"
    )
    write([Change("people/priya-shah.md", written, kept.version)], by="atlas", why="reading")
    after = read("people/priya-shah.md")
    assert after is not None
    assert "Asked for a discount." in after.text and after.text.endswith(TOUCHES)
    assert "made up" not in after.text

    without = PRIYA + "\nAsked again.\n"
    write([Change("people/priya-shah.md", without, after.version)], by="atlas", why="reading")
    last = read("people/priya-shah.md")
    assert last is not None and "Asked again." in last.text and last.text.endswith(TOUCHES)


def test_a_company_pages_words_under_the_touches_heading_are_its_own_and_kept() -> None:
    northwind = (
        "---\nkind: company\nname: Northwind\nupdated: 2026-10-23\n---\n\n# Northwind\n\n"
        "A company.\n\nUncertainties: none.\n\n## Touches from mail and calendar\n\n"
        "- 2026-10-20 call with Priya about pricing\n\n## Deals\n\nPilot.\n"
    )

    write([Change("companies/northwind.md", northwind)], by="atlas", why="reading")

    assert read("companies/northwind.md").text == northwind  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def test_a_page_ending_with_the_bare_touches_heading_keeps_one_section() -> None:
    write([Change("people/priya-shah.md", PRIYA + "\n" + TOUCHES)], by="a", why="t", touches=True)
    page = read("people/priya-shah.md")
    assert page is not None
    written = PRIYA + "\nAsked again.\n\n## Touches from mail and calendar"

    write([Change("people/priya-shah.md", written, page.version)], by="atlas", why="reading")

    after = read("people/priya-shah.md")
    assert after is not None and "Asked again." in after.text
    assert after.text.endswith(TOUCHES) and after.text.count("## Touches") == 1


RULES_ATLAS_SHIPS = "2cbbf74b33d3f8a22569e1d5c421e064860a0f97"


def test_a_change_to_the_rules_atlas_ships_lists_the_rules_it_shipped_before() -> None:
    now = version_of(first_rules())
    assert now == RULES_ATLAS_SHIPS, (
        f"rolodex_rules.md changed: add {RULES_ATLAS_SHIPS} to SHIPPED_BEFORE in "
        f"atlas/store/rolodex_rules_shipped.py, so a folder still holding it gets the new rules, "
        f"then set RULES_ATLAS_SHIPS here to {now}"
    )
    assert now not in SHIPPED_BEFORE


def test_rules_atlas_shipped_before_become_the_rules_it_ships_now_and_the_users_stay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = "# Rules of the Rolodex\n\nOld rules.\n"
    monkeypatch.setattr(rolodex_pages, "SHIPPED_BEFORE", frozenset({version_of(old)}))
    write([Change(RULES, old, version_of(first_rules()))], by="user", why="old rules")

    assert upgrade_rules() is True
    rules = read(RULES)
    assert rules is not None and rules.text == first_rules()
    assert upgrade_rules() is False

    users = first_rules() + "\nThe user's own rule.\n"
    write([Change(RULES, users, rules.version)], by="user", why="their rule")
    assert upgrade_rules() is False
    assert read(RULES).text == users  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def test_a_touches_section_the_model_wrote_under_the_old_rules_stays_with_what_follows() -> None:
    old = (
        PRIYA + "\n## Touches\n\n- 3 Oct: met at kickoff\n\n## You said\n\n- She is our champion.\n"
    )
    write([Change("people/priya-shah.md", old)], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None
    write(
        [Change("people/priya-shah.md", old + "\n" + TOUCHES, page.version)],
        by="atlas",
        why="touches",
        touches=True,
    )
    kept = read("people/priya-shah.md")
    assert kept is not None

    moved = old.replace("## You said", TOUCHES + "\n## You said") + "- Asked again.\n"
    write([Change("people/priya-shah.md", moved, kept.version)], by="atlas", why="reading")

    after = read("people/priya-shah.md")
    assert after is not None
    assert "- 3 Oct: met at kickoff" in after.text and "She is our champion." in after.text
    assert "- Asked again." in after.text
    assert after.text.endswith(TOUCHES) and after.text.count(TOUCHES) == 1


def test_the_rules_let_someone_the_user_only_met_get_a_page() -> None:
    who = first_rules().split("## Who gets a page", 1)[1].split("\n## ", 1)[0]
    assert "in a meeting with the user" in " ".join(who.split())


def test_deleting_a_file_that_isnt_there_is_refused_before_anything_is_written() -> None:
    merged = [Change("people/priya-shah.md", PRIYA), Change("people/priya.md", None)]

    with pytest.raises(Refused, match="doesn't exist"):
        write(merged, by="atlas", why="merge")

    assert read("people/priya-shah.md") is None
    assert search("Priya").hits == []


def test_windows_line_ends_are_written_as_unix_ones_so_a_version_is_gits_and_undo_works() -> None:
    made = write(
        [Change("people/priya-shah.md", PRIYA.replace("\n", "\r\n"))], by="atlas", why="reading"
    )

    page = read("people/priya-shah.md")
    assert page is not None and page.text == PRIYA
    kept = rolodex_pages.git(paths.rolodex_dir(), "rev-parse", "HEAD:people/priya-shah.md")
    assert page.version == kept.strip()
    undo(made.id, by="user", why="undo")
    assert read("people/priya-shah.md") is None


def test_check_takes_windows_line_ends_as_the_write_does() -> None:
    windows = [Change("people/priya-shah.md", PRIYA.replace("\n", "\r\n"))]

    rolodex_pages.check(windows, why="reading")

    write(windows, by="atlas", why="reading")


def test_a_phone_written_with_its_area_code_in_brackets_is_found_as_a_phone() -> None:
    write(
        [Change("people/sam-cole.md", SAM.replace("sam@acme.com", '"(415) 555-0177"'))],
        by="atlas",
        why="reading",
    )

    assert page_for_handle("415-555-0177") == "people/sam-cole.md"


def test_the_newest_change_is_the_commit_a_write_just_made() -> None:
    first = write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    assert rolodex_pages.head() == first.id

    again = PRIYA.replace("VP Sales", "Head of Sales")
    second = write([Change("people/priya-shah.md", again, version_of(PRIYA))], by="atlas", why="r")

    assert rolodex_pages.head() == second.id != first.id


def test_asking_for_the_newest_change_again_with_nothing_changed_does_not_run_git(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    newest = rolodex_pages.head()
    ran: list[tuple[str, ...]] = []
    real = rolodex_pages.git_bytes

    def counted(folder: Path, *args: str, given: bytes | None = None) -> bytes:
        ran.append(args)
        return real(folder, *args, given=given)

    monkeypatch.setattr(rolodex_pages, "git_bytes", counted)

    assert [rolodex_pages.head() for _ in range(5)] == [newest] * 5
    assert ran == []


def test_the_newest_change_is_right_after_gits_refs_are_packed_and_after_a_commit_on_them() -> None:
    first = write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    assert rolodex_pages.head() == first.id

    rolodex_pages.git(paths.rolodex_dir(), "pack-refs", "--all")
    assert rolodex_pages.head() == first.id

    again = PRIYA.replace("VP Sales", "Head of Sales")
    second = write([Change("people/priya-shah.md", again, version_of(PRIYA))], by="atlas", why="r")
    assert rolodex_pages.head() == second.id

    rolodex_pages.git(paths.rolodex_dir(), "pack-refs", "--all")
    assert rolodex_pages.head() == second.id


def test_opening_a_shaped_rolodex_index_does_not_write_to_it() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]

    with closing(sqlite3.connect(paths.rolodex_index())) as observer:
        (before,) = observer.execute("PRAGMA data_version").fetchone()
        with closing(rolodex_page_index.open_index(paths.rolodex_index())):
            pass
        assert [p.path for p in listed("person")] == ["people/priya-shah.md"]
        (after,) = observer.execute("PRAGMA data_version").fetchone()

    assert after == before


def test_opening_an_outdated_or_corrupt_rolodex_index_rebuilds_it() -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    index_file = paths.rolodex_index()
    with closing(sqlite3.connect(index_file)) as raw:
        raw.execute("UPDATE meta SET value = '0' WHERE key = 'shape'")
        raw.commit()

    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]

    index_file.write_bytes(b"not a sqlite file")
    assert [p.path for p in listed("person")] == ["people/priya-shah.md"]
