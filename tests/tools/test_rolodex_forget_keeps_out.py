"""Forgetting in a chat keeps what was forgotten out of every later write, until the user's own
word asks for it again."""

from contextlib import closing

from atlas.store import page_suggestions, rolodex_notes, suggestion_events
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.suggestion_events import STARTERS, Place
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import allowed, run

ACME = (
    "---\nkind: company\nname: Acme Robotics\ndomains: [acme.io]\nupdated: 2026-10-23\n---\n\n"
    "# Acme Robotics\n\nUncertainties: none.\n"
)


def _person(name: str, handles: str, body: str = "") -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles: [{handles}]\nupdated: 2026-10-23\n---\n\n"
        f"# {name}\n{body}\nUncertainties: none.\n"
    )


def test_a_forgotten_company_page_and_line_stay_out_of_later_writes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    priya = _person("Priya Shah", "priya@northwind.com", "\n- Moving to Lisbon in spring.\n")
    write(
        [Change("companies/acme-robotics.md", ACME), Change("people/priya-shah.md", priya)],
        by="atlas",
        why="reading",
    )
    (forgot,) = run(
        fake_openai,
        rpc,
        "Forget Acme Robotics, and forget that Priya is moving to Lisbon",
        (
            "UpdateRolodex",
            {
                "action": "forget",
                "pages": ["companies/acme-robotics.md"],
                "lines": ["Moving to Lisbon"],
                "why": "the user asked",
                "users_word": "Forget Acme Robotics",
            },
        ),
    )
    assert "won't keep it again" in allowed(fake_openai, rpc, forgot)["message"]

    company, line = run(
        fake_openai,
        rpc,
        "What's new?",
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "companies/acme-robotics.md", "text": ACME}],
                "why": "reading",
            },
        ),
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "raw/2026/10/gm-9.md", "text": "Priya is moving to Lisbon.\n"}],
                "why": "reading",
            },
        ),
    )

    assert "The user said to forget Acme Robotics" in company["error"]
    assert "The user said to forget “Moving to Lisbon”" in line["error"]
    assert read("companies/acme-robotics.md") is None


def test_a_page_the_user_stops_keeping_stays_stopped_and_a_merge_stops_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    tom = _person("Tom Reed", "tom@northwind.com")
    dana, dana_slack = _person("Dana Wu", "dana@x.com"), _person("Dana Wu", "slack:U0DANA")
    write(
        [
            Change("people/tom-reed.md", tom),
            Change("people/dana-wu.md", dana),
            Change("people/dana-wu-2.md", dana_slack),
        ],
        by="atlas",
        why="reading",
    )
    versions = {
        slug: page.version
        for slug in ("tom-reed", "dana-wu", "dana-wu-2")
        if (page := read(f"people/{slug}.md"))
    }
    merged = _person("Dana Wu", "dana@x.com, slack:U0DANA")

    (held,) = run(
        fake_openai,
        rpc,
        "Stop keeping a page on Tom Reed.",
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/tom-reed.md", "text": None, "version": versions["tom-reed"]}
                ],
                "why": "the user stopped Tom's page",
                "users_word": "Stop keeping a page on Tom Reed",
            },
        ),
    )
    stopped = allowed(fake_openai, rpc, held)
    (merge,) = run(
        fake_openai,
        rpc,
        "Dana's two pages are one person.",
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": "people/dana-wu.md", "text": merged, "version": versions["dana-wu"]},
                    {"path": "people/dana-wu-2.md", "text": None, "version": versions["dana-wu-2"]},
                ],
                "why": "merge",
                "users_word": "Dana's two pages are one person",
            },
        ),
    )
    assert stopped["versions"] == {}
    assert "won't keep a page on them again" in stopped["message"]
    assert "won't keep" not in merge["message"]
    kept = read("people/dana-wu.md")
    assert kept is not None

    again, dana_kept = run(
        fake_openai,
        rpc,
        "Anything new?",
        (
            "UpdateRolodex",
            {"action": "write", "files": [{"path": "people/tom-reed.md", "text": tom}], "why": "r"},
        ),
        (
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {
                        "path": "people/dana-wu.md",
                        "text": merged + "\n- Asked for a demo.\n",
                        "version": kept.version,
                    }
                ],
                "why": "r",
            },
        ),
    )
    assert "The user said to forget Tom Reed" in again["error"]
    assert dana_kept["versions"]


def test_a_forget_takes_the_rolodex_notes_about_what_it_forgets(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change("people/tom-reed.md", _person("Tom Reed", "tom@northwind.com"))],
        by="atlas",
        why="r",
    )
    notes = [
        ("people/tom-reed.md", "Is leaving in December.", "he's off in December"),
        ("Priya Shah", "Works with Tom Reed on the pilot.", "Tom and I run it"),
        ("Priya Shah", "Is moving to Lisbon in spring.", "Moving to Lisbon in spring"),
        ("Dana Wu", "Prefers mail.", "write to tom@northwind.com, not me"),
        ("Dana Wu", "Asked for a demo.", "can we see a demo"),
    ]
    with closing(connect()) as database:
        for about, claim, words in notes:
            rolodex_notes.leave(
                database,
                about=about,
                kind="person",
                claim=claim,
                words=words,
                source="chat",
                left_by="users_run",
                now=1.0,
            )
    (held,) = run(
        fake_openai,
        rpc,
        "Forget Tom Reed, and that Priya is moving to Lisbon",
        (
            "UpdateRolodex",
            {
                "action": "forget",
                "pages": ["people/tom-reed.md"],
                "lines": ["Moving to Lisbon"],
                "why": "the user asked",
                "users_word": "Forget Tom Reed",
            },
        ),
    )
    allowed(fake_openai, rpc, held)

    with closing(connect()) as database:
        assert [note.claim for note in rolodex_notes.pending(database)] == ["Asked for a demo."]


def test_a_forget_takes_the_suggestions_naming_what_it_forgets_and_every_kept_answer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change("people/tom-reed.md", _person("Tom Reed", "tom@northwind.com"))],
        by="atlas",
        why="r",
    )
    with closing(connect()) as database:
        suggestion_events.shown(
            database,
            Place("rolodex", "people/tom-reed.md"),
            ["Nudge Tom Reed about the pilot", "Look up the pilot's status"],
            day="2026-11-18",
            now=1.0,
        )
        suggestion_events.shown(
            database,
            Place("calendar", "November 2026"),
            ["Look up Northwind's news"],
            day="2026-11-18",
            now=1.0,
        )
        suggestion_events.picked(
            database,
            STARTERS,
            "Draft the pilot recap",
            "Draft the pilot recap for tom@northwind.com.",
            "click",
            day="2026-11-18",
            now=1.0,
        )
        page_suggestions.keep(database, "a-page", [], now=1.0)
        database.execute(
            "INSERT INTO day_starters (id, day, user_key, facts, starters, written_at)"
            " VALUES (1, '2026-11-18', 'k', '[]', '{}', 1.0)"
        )
    (held,) = run(
        fake_openai,
        rpc,
        "Forget Tom Reed",
        (
            "UpdateRolodex",
            {
                "action": "forget",
                "pages": ["people/tom-reed.md"],
                "lines": [],
                "why": "the user asked",
                "users_word": "Forget Tom Reed",
            },
        ),
    )
    allowed(fake_openai, rpc, held)

    with closing(connect()) as database:
        labels = database.execute("SELECT label FROM suggestion_events").fetchall()
        assert labels == [("Look up Northwind's news",)]
        assert database.execute("SELECT count(*) FROM page_suggestions").fetchone() == (0,)
        assert database.execute("SELECT count(*) FROM day_starters").fetchone() == (0,)


def test_a_forget_of_a_person_takes_the_suggestions_naming_them_by_first_name(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write(
        [Change("people/tom-reed.md", _person("Tom Reed", "tom@northwind.com"))],
        by="atlas",
        why="r",
    )
    with closing(connect()) as database:
        suggestion_events.shown(
            database,
            Place("meeting", "16b7aad1"),
            ["List roadmap questions for Tom", "Find 28 Oct notes on Tom", "Look up Tomsk"],
            day="2026-11-18",
            now=1.0,
        )
        suggestion_events.picked(
            database,
            STARTERS,
            "Draft the pilot recap",
            "Draft Tom's pilot recap for me.",
            "click",
            day="2026-11-18",
            now=1.0,
        )
    from atlas.store import search_embeddings

    with closing(connect()) as database:
        search_embeddings.save_rolodex_vectors(
            database,
            "test-model",
            [("people/tom-reed.md", "h1", b"\x00\x00\x80\x3f")],
        )
    (held,) = run(
        fake_openai,
        rpc,
        "Forget Tom Reed",
        (
            "UpdateRolodex",
            {
                "action": "forget",
                "pages": ["people/tom-reed.md"],
                "lines": [],
                "why": "the user asked",
                "users_word": "Forget Tom Reed",
            },
        ),
    )
    allowed(fake_openai, rpc, held)

    with closing(connect()) as database:
        labels = database.execute("SELECT label FROM suggestion_events").fetchall()
        assert labels == [("Look up Tomsk",)]
        emb = database.execute(
            "SELECT page_path FROM rolodex_embeddings WHERE page_path = ?",
            ("people/tom-reed.md",),
        ).fetchall()
        assert emb == []
