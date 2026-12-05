"""A reading's held copy of the Rolodex: what it writes is seen only inside it until it is
applied, applying keeps its history and merges with what changed meanwhile, a clash keeps the
Rolodex's words, a guardrail refusing leaves out only that file, and a Forget drops every copy."""

import datetime
import shutil
from contextlib import closing

from atlas import paths
from atlas.store import db, rolodex_forgotten
from atlas.store import rolodex_held as held_copy
from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_touch_section as section
from atlas.store.rolodex_forget import forget, forget_everything
from atlas.store.rolodex_history import history, undo
from atlas.store.rolodex_pages import INDEX, LOG, Change, read, search, write

TODAY = datetime.date(2026, 10, 23)

R = "reading-1"
P = "people/priya-shah.md"
RAJ = "people/raj-mehta.md"


def page(body: str = "VP Sales.", name: str = "Priya Shah") -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles: [priya@northwind.com]\nupdated: 2026-10-23\n"
        f"---\n\n# {name}\n\n{body}\n\nAsked about pricing.\n\nLikes trains.\n\n"
        "Uncertainties: none.\n"
    )


def raj(body: str = "At Acme.") -> str:
    return (
        "---\nkind: person\nname: Raj Mehta\nhandles: [raj@acme.com]\nupdated: 2026-10-23\n"
        f"---\n\n# Raj Mehta\n\n{body}\n\nUncertainties: none.\n"
    )


def real_git(*args: str) -> str:
    return pages.git(paths.rolodex_dir(paths.atlas_home()), *args)


def in_held(changes: list[Change], why: str = "reading") -> pages.Commit:
    with held_copy.held(R):
        return write(changes, by="atlas", why=why, reading=R)


def held_read(path: str) -> pages.Page | None:
    with held_copy.held(R):
        return read(path)


def no_copy_left() -> bool:
    return (
        held_copy.readings() == []
        and "held/" not in real_git("branch", "--list")
        and real_git("worktree", "list").count("\n") == 1
        and not any(paths.rolodex_held_dir().glob("*"))
    )


def test_a_held_write_is_seen_only_inside_the_held_copy() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    in_held([Change(P, page())])

    with held_copy.held(R):
        assert read(P) is not None
        assert [hit.page.path for hit in search("Priya").hits] == [P]
        assert pages.changed_by(R) == {P}
        assert pages.made() and pages.head() is not None
    assert read(P) is None
    assert search("Priya").hits == []
    assert pages.changed_by(R) == set()
    assert [c.why for c in history()] == ["Rolodex started"]
    assert held_copy.readings() == [R]


def test_its_changes_are_listed_file_by_file_with_their_diffs() -> None:
    write([Change(P, page())], by="atlas", why="before")
    held_copy.hold(R)
    base = held_read(P)
    assert base is not None
    in_held([Change(P, base.text.replace("VP Sales.", "CRO."), base.version)])
    in_held([Change(RAJ, raj())])

    listed = {each.path: each for each in held_copy.changes(R)}

    assert set(listed) == {P, RAJ}
    assert listed[RAJ].how == "made" and "+At Acme." in listed[RAJ].diff
    assert listed[P].how == "changed"
    assert "-VP Sales." in listed[P].diff and "+CRO." in listed[P].diff


def test_applied_it_is_in_the_rolodex_with_its_history_and_undo_and_the_copy_is_gone() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    in_held([Change(P, page())], why="first fill: Priya")
    first = held_read(P)
    assert first is not None
    in_held([Change(P, page("VP Sales, Northwind."), first.version)], why="second look")

    applied = held_copy.apply(R)

    assert applied.kept_real == [] and applied.refused == []
    assert len(applied.commits) == 2
    now = read(P)
    assert now is not None and "VP Sales, Northwind." in now.text
    assert [hit.page.path for hit in search("Northwind").hits] == [P]
    assert pages.changed_by(R) == {P}
    assert [c.why for c in history()][:2] == ["second look", "first fill: Priya"]
    assert no_copy_left()

    undo(applied.commits[-1].id, by="user", why="Undone", users_word="Undone")
    undone = read(P)
    assert undone is not None and "VP Sales, Northwind." not in undone.text


def test_a_chat_edit_to_another_part_of_the_same_page_keeps_both() -> None:
    write([Change(P, page())], by="atlas", why="before")
    held_copy.hold(R)
    base = held_read(P)
    assert base is not None
    in_held([Change(P, base.text.replace("VP Sales.", "VP Sales, signs POs."), base.version)])
    real = read(P)
    assert real is not None
    chess = real.text.replace("Likes trains.", "Likes trains and chess.")
    write([Change(P, chess, real.version)], by="user", why="chat")

    applied = held_copy.apply(R)

    now = read(P)
    assert now is not None and applied.kept_real == []
    assert "signs POs" in now.text and "chess" in now.text


def test_a_chat_edit_to_the_same_line_keeps_the_chats_and_leaves_out_the_readings() -> None:
    write([Change(P, page())], by="atlas", why="before")
    held_copy.hold(R)
    base = held_read(P)
    assert base is not None
    in_held([Change(P, base.text.replace("VP Sales.", "CRO."), base.version)])
    real = read(P)
    assert real is not None
    write([Change(P, real.text.replace("VP Sales.", "CFO."), real.version)], by="user", why="chat")

    applied = held_copy.apply(R)

    assert applied.kept_real == [P]
    now = read(P)
    assert now is not None and "CFO." in now.text and "CRO." not in now.text
    assert "<<<<<<<" not in now.text
    assert no_copy_left()


def test_log_and_index_both_added_to_keep_both_sides_lines() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    log, index = held_read(LOG), held_read(INDEX)
    assert log is not None and index is not None
    in_held(
        [
            Change(LOG, log.text + "## [2026-10-23 03:00] first fill | 8 people\n", log.version),
            Change(
                INDEX,
                index.text.replace("## People\n", "## People\n\n- [[people/aaron]] reading\n"),
                index.version,
            ),
        ]
    )
    real_log, real_index = read(LOG), read(INDEX)
    assert real_log is not None and real_index is not None
    write(
        [
            Change(LOG, real_log.text + "## [2026-10-23 03:05] user | chat\n", real_log.version),
            Change(
                INDEX,
                real_index.text.replace("## People\n", "## People\n\n- [[people/zed]] chat\n"),
                real_index.version,
            ),
        ],
        by="atlas",
        why="chat",
    )

    applied = held_copy.apply(R)

    assert applied.kept_real == [] and applied.refused == []
    now_log, now_index = read(LOG), read(INDEX)
    assert now_log is not None and now_index is not None
    assert "first fill | 8 people" in now_log.text and "user | chat" in now_log.text
    assert "aaron" in now_index.text and "zed" in now_index.text


def test_touches_code_added_meanwhile_stay_and_the_readings_words_land() -> None:
    touches = f"{section.HEADING}\n\n- 2026-10-20 email: Pricing\n"
    write([Change(P, section.joined(page(), touches))], by="atlas", why="touches", touches=True)
    held_copy.hold(R)
    base = held_read(P)
    assert base is not None
    in_held([Change(P, base.text.replace("VP Sales.", "CRO."), base.version)])
    real = read(P)
    assert real is not None
    body, _ = section.split(real.text)
    more = touches + "- 2026-10-23 meeting: Demo\n"
    write([Change(P, section.joined(body, more), real.version)], by="atlas", why="t", touches=True)

    held_copy.apply(R)

    now = read(P)
    assert now is not None and "CRO." in now.text and "Demo" in now.text


def test_both_making_the_same_new_page_keeps_the_chats() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    in_held([Change(P, page("From the reading."))])
    write([Change(P, page("From chat."))], by="user", why="chat")

    applied = held_copy.apply(R)

    assert applied.kept_real == [P]
    now = read(P)
    assert now is not None and "From chat." in now.text


def test_a_person_forgotten_meanwhile_is_left_out_and_the_rest_of_the_change_lands() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    in_held([Change(P, page()), Change(RAJ, raj())])
    mark = rolodex_forgotten.of_page(page(), P)
    assert mark is not None
    with closing(db.open_database()) as database:
        rolodex_forgotten.mark(database, [mark], now=1.0)
        database.commit()

    applied = held_copy.apply(R)

    assert applied.refused == [P]
    assert read(P) is None and read(RAJ) is not None


def test_a_copy_dropped_leaves_the_rolodex_as_it_was_and_no_trace() -> None:
    pages.ensure_folder()
    head = pages.head()
    held_copy.hold(R)
    in_held([Change(P, page())])

    held_copy.drop(R)

    assert pages.head() == head and read(P) is None
    assert no_copy_left()


def test_a_copy_whose_folder_vanished_is_broken_and_still_dropped_whole() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    in_held([Change(P, page())])
    assert not held_copy.broken(R)
    shutil.rmtree(held_copy.folder(R))

    assert held_copy.readings() == [] and held_copy.broken(R)
    held_copy.drop(R)

    assert no_copy_left()


def test_a_branch_left_by_a_lost_folder_goes_when_the_next_copy_is_made() -> None:
    pages.ensure_folder()
    held_copy.hold(R)
    shutil.rmtree(held_copy.folder(R))

    held_copy.hold("reading-2")

    assert real_git("branch", "--list", "--format=%(refname:short)").split() == [
        "held/reading-2",
        "main",
    ]


def test_a_held_write_with_no_copy_makes_one_from_the_rolodex_as_it_is() -> None:
    write([Change(P, page())], by="atlas", why="before")

    in_held([Change(RAJ, raj())])

    assert held_read(P) is not None and held_read(RAJ) is not None
    assert read(RAJ) is None


def test_a_forget_drops_every_held_copy_first_and_a_later_write_starts_a_fresh_one() -> None:
    write([Change(P, page())], by="atlas", why="before")
    held_copy.hold(R)
    in_held([Change(RAJ, raj("Works with Priya Shah."))])

    forget(lines=[], pages=[P], why="forget Priya", today=TODAY)

    assert no_copy_left()
    in_held([Change(RAJ, raj())])
    assert held_read(P) is None
    applied = held_copy.apply(R)
    now = read(RAJ)
    assert applied.refused == [] and now is not None and "Priya" not in now.text
    assert "Works with Priya" not in real_git("log", "--all", "-p")


def test_forget_everything_drops_every_held_copy() -> None:
    write([Change(P, page())], by="atlas", why="before")
    held_copy.hold(R)
    in_held([Change(RAJ, raj())])

    forget_everything(TODAY)

    assert held_copy.readings() == [] and not paths.rolodex_held_dir().exists()
    assert read(P) is None and read(RAJ) is None
