"""The user's Undo in a page's History over /ws: a page the user asked Atlas to remove comes back
with the mark that delete left lifted, never a mark a forget left, and every refusal reaches the
app said to the user, not in the words Atlas's model is told."""

from contextlib import closing
from typing import Any

import pytest

from atlas.forgotten_topics import topic_of
from atlas.store import rolodex_forgotten
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import allowed, run

type Json = dict[str, Any]


def _person(name: str, handle: str, body: str = "") -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles: [{handle}]\nupdated: 2026-10-23\n---\n\n"
        f"# {name}\n{body}\nUncertainties: none.\n"
    )


TOM = _person("Tom Reed", "tom@northwind.com")
ACME = (
    "---\nkind: company\nname: Acme Robotics\ndomains: [acme.io]\nupdated: 2026-10-23\n---\n\n"
    "# Acme Robotics\n\nUncertainties: none.\n"
)


def _stop_keeping(fake_openai: FakeOpenAI, rpc: Rpc, path: str, said: str) -> None:
    page = read(path)
    assert page is not None
    (held,) = run(
        fake_openai,
        rpc,
        said,
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": path, "text": None, "version": page.version}],
                "why": "the user asked to remove it",
                "users_word": said,
            },
        ),
    )
    assert "won't keep a page on them again" in allowed(fake_openai, rpc, held)["message"]


def _forget(fake_openai: FakeOpenAI, rpc: Rpc, path: str, said: str) -> None:
    (held,) = run(
        fake_openai,
        rpc,
        said,
        (
            "UpdateRolodex",
            {"action": "forget", "pages": [path], "why": "the user asked", "users_word": said},
        ),
    )
    allowed(fake_openai, rpc, held)


def _marked() -> list[tuple[str, ...]]:
    with closing(connect()) as database:
        rows = database.execute("SELECT names, handles FROM rolodex_forgotten ORDER BY id")
        return [(names, handles) for names, handles in rows]


def _users_change(rpc: Rpc, path: str) -> Json:
    changes = rpc.call("rolodex.history", {"path": path})["changes"]
    return next(change for change in changes if change["by"] == "user")


def _refusal(rpc: Rpc, change: str) -> str:
    with pytest.raises(RpcError) as refused:
        rpc.call("rolodex.undo", {"change": change})
    return refused.value.message


def test_the_users_undo_of_a_page_they_asked_to_remove_puts_it_back_and_lifts_that_mark(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change("people/tom-reed.md", TOM), Change("companies/acme-robotics.md", ACME)],
        by="atlas",
        why="reading",
    )
    _forget(fake_openai, rpc, "companies/acme-robotics.md", "Forget Acme Robotics")
    _stop_keeping(fake_openai, rpc, "people/tom-reed.md", "Remove Tom Reed")
    write(
        [Change("people/omar-reyes.md", _person("Omar Reyes", "omar@x.com"))], by="atlas", why="r"
    )
    removed = _users_change(rpc, "people/tom-reed.md")

    rpc.call("rolodex.undo", {"change": removed["id"]})

    back = read("people/tom-reed.md")
    assert back is not None
    assert back.text == TOM
    assert _marked() == [('["Acme Robotics"]', '["acme.io"]')]
    write(
        [
            Change(
                "people/tom-reed.md",
                TOM.replace("# Tom Reed\n", "# Tom Reed\n\n- VP.\n"),
                back.version,
            )
        ],
        by="atlas",
        why="reading",
        from_code=True,
    )


def _northwind(body: str) -> str:
    return (
        "---\nkind: company\nname: Northwind\ndomains: [northwind.com]\nupdated: 2026-10-23\n"
        f"---\n\n# Northwind\n\n{body}\n\nUncertainties: none.\n"
    )


NAMED = _northwind("A prospect.\n\nTheir contact, Tom Reed, asked for a case study.")
UNNAMED = _northwind("A prospect.")


def test_a_page_naming_a_person_the_user_removed_is_refused_until_the_undo_puts_them_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change("people/tom-reed.md", TOM), Change("companies/northwind.md", NAMED)],
        by="atlas",
        why="reading",
    )
    said = "Delete Tom Reed from my Rolodex"
    tom, northwind = read("people/tom-reed.md"), read("companies/northwind.md")
    assert tom is not None and northwind is not None
    (held,) = run(
        fake_openai,
        rpc,
        said,
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/tom-reed.md", "text": None, "version": tom.version},
                    {
                        "path": "companies/northwind.md",
                        "text": UNNAMED,
                        "version": northwind.version,
                    },
                ],
                "why": "the user asked to delete Tom Reed",
                "users_word": said,
            },
        ),
    )
    allowed(fake_openai, rpc, held)
    northwind = read("companies/northwind.md")
    assert northwind is not None

    (refused,) = run(
        fake_openai,
        rpc,
        "Tidy Northwind's page",
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "companies/northwind.md", "text": NAMED, "version": northwind.version}
                ],
                "why": "tidied the opening",
            },
        ),
    )

    assert str(refused.get("error")).startswith("The user said to forget Tom Reed"), refused
    assert read("companies/northwind.md") == northwind
    rpc.call("rolodex.undo", {"change": _users_change(rpc, "people/tom-reed.md")["id"]})
    back = [read(p) for p in ("people/tom-reed.md", "companies/northwind.md")]
    assert [page.text if page else None for page in back] == [TOM, NAMED]
    assert _marked() == []


def test_an_undo_never_lifts_what_a_forget_left_and_says_so_to_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [
            Change("people/tom-reed.md", TOM),
            Change("people/tom-reed-2.md", _person("Tom Reed", "tom@other.com")),
        ],
        by="atlas",
        why="reading",
    )
    _forget(fake_openai, rpc, "people/tom-reed-2.md", "Forget the other Tom Reed")
    _stop_keeping(fake_openai, rpc, "people/tom-reed.md", "Remove Tom Reed")
    marks = _marked()
    removed = _users_change(rpc, "people/tom-reed.md")

    said = _refusal(rpc, removed["id"])

    assert said == (
        "You said to forget Tom Reed, so Atlas keeps no page on them until you ask for one in chat."
    )
    assert read("people/tom-reed.md") is None
    assert _marked() == marks


def test_an_undo_a_later_change_holds_up_says_so_to_the_user(rpc: Rpc) -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")
    for title in ("VP", "CEO"):
        page = read("people/tom-reed.md")
        assert page is not None
        text = TOM.replace("# Tom Reed\n", f"# Tom Reed\n\n- {title}.\n")
        write([Change("people/tom-reed.md", text, page.version)], by="atlas", why=title)
    older = rpc.call("rolodex.history", {"path": "people/tom-reed.md"})["changes"][1]

    assert _refusal(rpc, older["id"]) == "Tom Reed changed after it. Undo the later change first."


def test_an_undo_of_no_change_says_so_to_the_user(rpc: Rpc) -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")

    assert _refusal(rpc, "0123456789abcdef") == "That change isn't one Atlas can undo."
    assert _refusal(rpc, "not-a-change") == "That change isn't one Atlas can undo."


def test_an_undo_putting_back_an_address_another_page_holds_says_so_to_the_user(
    rpc: Rpc,
) -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")
    page = read("people/tom-reed.md")
    assert page is not None
    write([Change("people/tom-reed.md", None, page.version)], by="atlas", why="merge")
    removed = rpc.call("rolodex.history", {"path": "people/tom-reed.md"})["changes"][0]
    write(
        [Change("people/thomas-reed.md", _person("Thomas Reed", "tom@northwind.com"))],
        by="atlas",
        why="r",
    )

    assert _refusal(rpc, removed["id"]) == (
        "Thomas Reed's page holds tom@northwind.com now, and it can be on one page only."
    )


def test_an_undo_bringing_back_a_line_the_user_forgot_says_so_to_the_user(rpc: Rpc) -> None:
    lisbon = TOM.replace("# Tom Reed\n", "# Tom Reed\n\n- Tom is moving to Lisbon in May.\n")
    write([Change("people/tom-reed.md", lisbon)], by="atlas", why="reading")
    page = read("people/tom-reed.md")
    assert page is not None
    write([Change("people/tom-reed.md", TOM, page.version)], by="atlas", why="tidied")
    tidied = rpc.call("rolodex.history", {"path": "people/tom-reed.md"})["changes"][0]
    with closing(connect()) as database:
        rolodex_forgotten.keep_marker(
            database, [topic_of("Tom is moving to Lisbon in May.")], now=1.0
        )

    said = _refusal(rpc, tidied["id"])

    assert said.startswith("You said to forget “")
    assert said.endswith("”, and undoing that change would write it back.")
