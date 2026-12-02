"""The Rolodex's pages over /ws as the app reads them: the list with each person's tab, one page
whole with its links and deals, a source note, History and the user's undo, which their followers
hear of as rolodex.changed."""

from contextlib import closing
from typing import Any, get_args

import pytest

from atlas.api.contracts.rolodex_pages import Relationship, RolodexTab
from atlas.api.rolodex_pages import tab_of
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.store import rolodex_envelopes, rolodex_log, rolodex_to_read
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_top_block import RELATIONSHIPS
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
company: companies/northwind
title: VP Sales
relationship: client
last_touch: 2026-10-22
waiting_on_user: true
owes:
  - {who: user, what: send pricing, due: 2026-10-25, source: raw/2026/10/gm-1.md}
updated: 2026-10-23
---

# Priya Shah

Met with [[people/raj-mehta]] at the kickoff ([note](../raw/2026/10/gm-1.md)).

Uncertainties: none.
"""
NORTHWIND = """---
kind: company
name: Northwind
domains: [northwind.com]
deals:
  - {name: Pilot, stage: negotiating, amount: 30000, currency: USD, people: [people/priya-shah]}
updated: 2026-10-23
---

# Northwind

Uncertainties: none.
"""
RAJ = (
    "---\nkind: person\nname: Raj Mehta\npitch: true\nupdated: 2026-10-23\n---\n\n# Raj\n"
    "\nUncertainties: none.\n"
)
NOTE = 'From priya@northwind.com, 21 Oct: "Send pricing by Friday?"\n'


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [
            Change("people/priya-shah.md", PRIYA),
            Change("companies/northwind.md", NORTHWIND),
            Change("people/raj-mehta.md", RAJ),
            Change("raw/2026/10/gm-1.md", NOTE),
        ],
        by="atlas",
        why="reading",
    )


def test_the_list_shows_each_page_from_its_top_block_with_its_tab(rpc: Rpc) -> None:
    listed = rpc.call("rolodex.pages")

    by_path = {page["path"]: page for page in listed["pages"]}
    assert by_path["people/priya-shah.md"] == {
        "path": "people/priya-shah.md",
        "kind": "person",
        "name": "Priya Shah",
        "title": "VP Sales",
        "company": "companies/northwind.md",
        "company_name": "Northwind",
        "relationship": "client",
        "colleague": False,
        "pitch": False,
        "left_out": None,
        "last_touch": "2026-10-22",
        "waiting_on_user": True,
        "user_owes": 1,
        "labels": [],
        "updated": "2026-10-23",
        "tab": "clients",
        "emails": ["priya@northwind.com"],
        "open_deal": {"amount": 30000.0, "currency": "USD"},
        "deal": None,
        "people": [],
        "shown_on": ["all", "owed", "clients", "pipeline", "waiting"],
    }
    [raj] = rpc.call("rolodex.pages", {"tab": "pitches"})["pages"]
    [northwind] = rpc.call("rolodex.pages", {"tab": "companies"})["pages"]
    assert raj["tab"] == "pitches"
    assert northwind["tab"] is None
    assert listed["first_fill"] == {
        "begun": False,
        "done": False,
        "reached_back_to": None,
        "people_left": None,
    }
    assert listed["within_reach"] == []
    assert listed["more"] is False
    assert [p["path"] for p in rpc.call("rolodex.pages", {"words": "vp sales"})["pages"]] == [
        "people/priya-shah.md"
    ]


def test_a_company_with_no_page_yet_is_named_from_its_path_not_shown_as_one(rpc: Rpc) -> None:
    ola = (
        "---\nkind: person\nname: Ola Berg\ncompany: companies/initech-labs\n"
        "updated: 2026-10-23\n---\n\nUncertainties: none.\n"
    )
    write([Change("people/ola-berg.md", ola)], by="atlas", why="reading")

    listed = rpc.call("rolodex.pages", {"named": ["Ola Berg"]})
    page = rpc.call("rolodex.page", {"path": "people/ola-berg.md"})["page"]

    ola_row = next(p for p in listed["pages"] if p["path"] == "people/ola-berg.md")
    assert ola_row["company"] == "companies/initech-labs.md"
    assert ola_row["company_name"] == "Initech Labs"
    assert page["entry"]["company_name"] == "Initech Labs"


def test_a_page_written_about_the_user_is_shown_to_them_as_you(rpc: Rpc) -> None:
    """Pages stay written about "the user", as the model reads them; the app shows them said to
    the user (.scratch/verification-2026-11-03/spec.md, decision 7)."""
    about_the_user = PRIYA.replace(
        "Met with",
        "Priya is the user's contact on the pilot. Whose move: the user's. The user promised"
        " pricing: \"I'll send the user's deck.\"\n\nMet with",
    )
    version = read("people/priya-shah.md")
    assert version is not None
    write(
        [Change("people/priya-shah.md", about_the_user, version.version)], by="atlas", why="reading"
    )

    page = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]

    assert "Priya is the user's contact on the pilot." in page["body"]
    assert page["shown_body"] == page["body"].replace(
        "Priya is the user's contact on the pilot. Whose move: the user's. The user promised",
        "Priya is your contact on the pilot. Whose move: yours. You promised",
    )


def test_the_wire_names_every_relationship_a_page_may_say_and_no_other() -> None:
    assert set(get_args(Relationship.__value__)) == RELATIONSHIPS


def test_the_wire_names_every_tab_a_top_block_can_put_someone_on_and_no_other() -> None:
    tops: list[dict[str, Any]] = [
        {"colleague": True},
        {"pitch": True},
        {"waiting_on_user": True},
        {},
        *({"relationship": relationship} for relationship in RELATIONSHIPS),
    ]
    produced = {tab_of(top) for top in tops} - {None}

    assert set(get_args(RolodexTab.__value__)) == produced


def test_a_pages_own_entry_carries_the_open_deal_its_row_in_the_list_does(rpc: Rpc) -> None:
    row = next(
        p
        for p in rpc.call("rolodex.pages", {"tab": "clients"})["pages"]
        if p["path"] == "people/priya-shah.md"
    )
    page = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]

    assert page["entry"]["open_deal"] == row["open_deal"] == {"amount": 30000.0, "currency": "USD"}


def test_a_page_reads_whole_with_its_links_both_ways(rpc: Rpc) -> None:
    priya = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]
    northwind = rpc.call("rolodex.page", {"path": "companies/northwind.md"})["page"]

    assert priya["body"].startswith("\n# Priya Shah\n")
    assert priya["handles"] == ["priya@northwind.com"]
    assert priya["owes"] == [
        {"who": "user", "what": "send pricing", "due": "2026-10-25", "lapsed": False}
    ]
    assert priya["links_to"] == [
        {"path": "companies/northwind.md", "name": "Northwind"},
        {"path": "people/raj-mehta.md", "name": "Raj Mehta"},
    ]
    assert priya["linked_from"] == [{"path": "companies/northwind.md", "name": "Northwind"}]
    assert northwind["deals"] == [
        {
            "name": "Pilot",
            "stage": "negotiating",
            "crm_stage": None,
            "amount": 30000.0,
            "currency": "USD",
            "close": None,
            "people": [{"path": "people/priya-shah.md", "name": "Priya Shah"}],
            "page": None,
        }
    ]
    assert rpc.call("rolodex.page", {"path": "people/nobody.md"}) == {"page": None}
    by_address = rpc.call("rolodex.page", {"handle": "Priya@Northwind.com"})["page"]
    assert by_address["entry"]["path"] == "people/priya-shah.md"
    assert rpc.call("rolodex.source", {"path": "raw/2026/10/gm-1.md"}) == {"text": NOTE}


def test_a_company_page_says_how_to_reach_it_and_who_works_there(rpc: Rpc) -> None:
    """A company's page has its website and domains, and its people: those whose page names it as
    their company, and those on its deals whose page names no company, each with their role and
    first address written as their own page shows it. Someone on its deal at another company is
    that company's."""
    contoso = (
        "---\nkind: company\nname: Contoso\nwebsite: https://contoso.example\n"
        "domains: [contoso.example]\ndeals:\n"
        "  - {name: Rollout, stage: meeting, people: [people/omar-haddad, people/priya-shah]}\n"
        "updated: 2026-10-23\n---\n\n# Contoso\n\nUncertainties: none.\n"
    )
    elena = (
        "---\nkind: person\nname: Elena Ruiz\n"
        "handles: ['+1 415 555 0100', 'Elena Ruiz <Elena@Contoso.example>']\n"
        "company: companies/contoso\ntitle: COO\nupdated: 2026-10-23\n---\n\n# Elena\n"
        "\nUncertainties: none.\n"
    )
    omar = (
        "---\nkind: person\nname: Omar Haddad\nhandles: ['mailto:Omar@Contoso.example']\n"
        "updated: 2026-10-23\n---\n\n# Omar\n\nUncertainties: none.\n"
    )
    write(
        [
            Change("companies/contoso.md", contoso),
            Change("people/elena-ruiz.md", elena),
            Change("people/omar-haddad.md", omar),
        ],
        by="atlas",
        why="reading",
    )

    northwind = rpc.call("rolodex.page", {"path": "companies/northwind.md"})["page"]
    contoso_page = rpc.call("rolodex.page", {"path": "companies/contoso.md"})["page"]
    priya = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]
    elena_page = rpc.call("rolodex.page", {"path": "people/elena-ruiz.md"})["page"]

    assert (northwind["website"], northwind["domains"]) == (None, ["northwind.com"])
    assert northwind["people"] == [
        {
            "path": "people/priya-shah.md",
            "name": "Priya Shah",
            "title": "VP Sales",
            "handle": "priya@northwind.com",
        }
    ]
    assert contoso_page["website"] == "https://contoso.example"
    assert contoso_page["people"] == [
        {
            "path": "people/elena-ruiz.md",
            "name": "Elena Ruiz",
            "title": "COO",
            "handle": "elena@contoso.example",
        },
        {
            "path": "people/omar-haddad.md",
            "name": "Omar Haddad",
            "title": None,
            "handle": "omar@contoso.example",
        },
    ]
    assert "elena@contoso.example" in elena_page["handles"]
    assert (priya["website"], priya["domains"], priya["people"]) == (None, [], [])


def test_what_is_owed_has_lapsed_after_three_quiet_weeks_unless_its_due_date_is_ahead(
    rpc: Rpc,
) -> None:
    """ESO-177: a vendor last in touch 8 April still had "Next: name times for a scoping call"
    pushed on their page in November. The fixtures' clock reads 2026-10-09."""
    owes = (
        "owes:\n"
        "  - {who: user, what: name times for a call, source: raw/2026/10/gm-1.md}\n"
        "  - {who: user, what: send the contract, due: 2026-10-20, source: raw/2026/10/gm-1.md}\n"
        "  - {who: user, what: send the deck, due: 2026-09-05, source: raw/2026/10/gm-1.md}\n"
        "  - {who: user, what: the order form, due: '20260905', source: raw/2026/10/gm-1.md}\n"
        "  - {who: them, what: a ballpark estimate, source: raw/2026/10/gm-1.md}"
    )

    def page(slug: str, last_touch: str) -> Change:
        return Change(
            f"people/{slug}.md",
            f"---\nkind: person\nname: {slug}\nrelationship: vendor\nlast_touch: {last_touch}\n"
            f"{owes}\nupdated: 2026-10-01\n---\n\n# {slug}\n\nUncertainties: none.\n",
        )

    write([page("quiet", "2026-09-18"), page("recent", "2026-09-19")], by="atlas", why="reading")

    def lapsed(slug: str) -> list[bool]:
        read = rpc.call("rolodex.page", {"path": f"people/{slug}.md"})["page"]
        return [owed["lapsed"] for owed in read["owes"]]

    assert lapsed("quiet") == [True, False, True, True, True]
    assert lapsed("recent") == [False, False, False, False, False]


def test_a_source_note_is_shown_without_its_top_block_saying_where_the_item_lives(
    rpc: Rpc,
) -> None:
    body = "# seed-contacts.csv\n\n- What: a CRM export handed in for the Rolodex.\n"
    write(
        [Change("raw/2026/11/seed-contacts.md", f"---\nwhere: upload u_f8a64bc9247f\n---\n{body}")],
        by="atlas",
        why="reading",
    )

    assert rpc.call("rolodex.source", {"path": "raw/2026/11/seed-contacts.md"}) == {"text": body}


def test_the_users_own_word_and_a_senders_words_are_shown_as_they_were_written(rpc: Rpc) -> None:
    """Seen in the real app 2026-11-16: a page showed the user's word as "Atlas said", and the
    Source drawer an email's "Could you send" as "Could Atlas send"."""
    said = PRIYA.replace(
        "Met with",
        "The user owes them the pricing.\n\n- **You said** (2026-11-16): she is VP Operations."
        "\n\nMet with",
    )
    version = read("people/priya-shah.md")
    assert version is not None
    write([Change("people/priya-shah.md", said, version.version)], by="atlas", why="reading")
    note = "Email from Priya Shah to the user.\n\n> Could you send the pricing by Thursday?\n"
    write([Change("raw/2026/10/gm-3.md", note)], by="atlas", why="reading")

    page = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]
    source = rpc.call("rolodex.source", {"path": "raw/2026/10/gm-3.md"})["text"]

    assert "You owe them the pricing." in page["shown_body"]
    assert "- **You said** (2026-11-16): she is VP Operations." in page["shown_body"]
    assert source == "Email from Priya Shah to you.\n\n> Could you send the pricing by Thursday?\n"


def test_a_source_note_and_history_written_about_the_user_are_shown_to_them_as_you(
    rpc: Rpc,
) -> None:
    note = (
        "Email from Bitbug to the user, 23 October 2026. It draws on the user's own email"
        " history.\n"
    )
    write([Change("raw/2026/10/gm-2.md", note)], by="atlas", why="Read the user's mail from Bitbug")

    shown = rpc.call("rolodex.source", {"path": "raw/2026/10/gm-2.md"})["text"]
    [change] = rpc.call("rolodex.history", {"path": "raw/2026/10/gm-2.md"})["changes"]

    assert shown == (
        "Email from Bitbug to you, 23 October 2026. It draws on your own email history.\n"
    )
    assert change["why"] == "Read your mail from Bitbug"


def _from(address: str, name: str, at: float) -> rolodex_envelopes.Item:
    return rolodex_envelopes.Item(
        "email",
        f"m-{address}",
        f"t-{address}",
        at,
        "Hello",
        address,
        False,
        ((address, name, "from"),),
    )


def test_the_first_fill_says_how_far_back_it_has_read_then_how_many_people_are_left(
    rpc: Rpc,
) -> None:
    """Once the mail is read back, how far back stays the window's start; the people on it are
    what moves (.scratch/verification-2026-11-03/issues/33-rolodex-progress-line.md)."""
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_envelopes.read_of(
            database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
        )
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400)],
            cursor="next",
            reached=now - 30 * 86400,
            done=False,
            now=now,
        )
    reading_back = rpc.call("rolodex.pages")["first_fill"]
    with closing(connect()) as database:
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("raj@acme.com", "Raj Mehta", now - 400 * 86400)],
            cursor=None,
            reached=now - 3 * 365 * 86400,
            done=True,
            now=now,
        )
    read_back = rpc.call("rolodex.pages")["first_fill"]

    assert (reading_back["reached_back_to"], reading_back["people_left"]) == ("2026-09-26", None)
    assert (read_back["reached_back_to"], read_back["people_left"]) == (None, 2)
    assert read_back["done"] is False


def test_the_first_fill_goes_on_while_a_reading_holds_the_last_people(rpc: Rpc) -> None:
    """Seen in the real app 2026-11-16: with a mailbox just connected and its one batch of seven
    people being read, the Rolodex said the first fill was done and showed its empty page."""
    now = 1_793_000_000.0
    with closing(connect()) as database:
        mail = save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=tuple(GOOGLE_SCOPES),
            now=now,
        )
        rolodex_envelopes.read_of(
            database, mail.id, "mail", connected_at=now, reads_back_to=now - 3 * 365 * 86400
        )
        rolodex_envelopes.read_back(
            database,
            mail.id,
            "mail",
            [_from("sam@acme.com", "Sam Lee", now - 86400)],
            cursor=None,
            reached=now - 3 * 365 * 86400,
            done=True,
            now=now,
        )
        batch = rolodex_to_read.next_batch(database, people=10, threads=10)
        rolodex_to_read.give(database, "the-reading-at-work", batch, log_headings=0)
    rolodex_log.add("first fill", "imessage: back to 2026-10-01", at="2026-10-26 09:00")

    being_read = rpc.call("rolodex.pages")["first_fill"]

    assert [person.address for person in batch] == ["sam@acme.com"]
    assert being_read["begun"] is True
    assert being_read["done"] is False
    assert being_read["people_left"] == 1


def test_the_users_undo_from_history_puts_a_change_back_and_followers_hear(rpc: Rpc) -> None:
    rpc.call("rolodex.pages")
    page = read("people/priya-shah.md")
    assert page is not None
    write(
        [Change("people/priya-shah.md", PRIYA.replace("client", "prospect"), page.version)],
        by="atlas",
        why="reading",
    )
    changes = rpc.call("rolodex.history", {"path": "people/priya-shah.md"})["changes"]
    assert [(c["by"], c["why"]) for c in changes] == [("atlas", "reading"), ("atlas", "reading")]

    undone = rpc.call("rolodex.undo", {"change": changes[0]["id"]})

    assert undone["change"]["by"] == "user"
    assert read("people/priya-shah.md").text == PRIYA  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    assert history()[0].by == "user"
    assert rpc.event()["type"] == "rolodex.changed"
    with pytest.raises(RpcError):
        rpc.call("rolodex.undo", {"change": changes[0]["id"]})


def test_the_apps_undo_with_its_request_key_is_answered_before_followers_hear(rpc: Rpc) -> None:
    rpc.call("rolodex.pages")
    page = read("people/priya-shah.md")
    assert page is not None
    write(
        [Change("people/priya-shah.md", PRIYA.replace("client", "prospect"), page.version)],
        by="atlas",
        why="reading",
    )
    change = rpc.call("rolodex.history", {"path": "people/priya-shah.md"})["changes"][0]

    asked = rpc.send("rolodex.undo", {"change": change["id"], "request_key": "undo-1"})

    assert "rolodex.changed" not in rpc.before_answer(asked)
    while rpc.event()["type"] != "rolodex.changed":
        pass


def test_history_past_its_newest_changes_is_read_by_leaving_those_out(rpc: Rpc) -> None:
    for i in range(1, 56):
        page = read("people/priya-shah.md")
        assert page is not None
        changed = PRIYA.replace("VP Sales", f"VP Sales {i}")
        write(
            [Change("people/priya-shah.md", changed, page.version)], by="atlas", why=f"change {i}"
        )

    newest = rpc.call("rolodex.history", {"path": "people/priya-shah.md"})["changes"]
    older = rpc.call("rolodex.history", {"path": "people/priya-shah.md", "skip": 50})["changes"]

    assert [c["why"] for c in newest] == [f"change {i}" for i in range(55, 5, -1)]
    assert [c["why"] for c in older] == [f"change {i}" for i in range(5, 0, -1)] + ["reading"]


def test_fix_on_a_page_is_the_users_ask_and_atlas_changes_the_page_now(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    page = read("people/priya-shah.md")
    assert page is not None
    fixed = PRIYA.replace("title: VP Sales", "title: CRO")
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/priya-shah.md", "text": fixed, "version": page.version}],
                "why": "the user's fix",
                "users_word": "She's the CRO now",
            },
        )
    )
    fake_openai.reply("Changed her title to CRO.")

    rpc.call(
        "page.ask",
        {"page": {"kind": "rolodex", "id": "people/priya-shah.md"}, "text": "She's the CRO now"},
    )
    rpc.events_until_complete()

    assert "people/priya-shah.md" in str(conversation(fake_openai.requests[0]))
    assert read("people/priya-shah.md").text == fixed  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    assert history("people/priya-shah.md")[0].users_word == "She's the CRO now"


def test_undo_from_history_puts_back_every_page_one_ask_changed_across_its_writes(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    company, person = read("companies/northwind.md"), read("people/priya-shah.md")
    assert company is not None and person is not None
    said = "The Northwind pilot grew to 45,000 after Priya's call"
    grown = NORTHWIND.replace("amount: 30000", "amount: 45000")
    noted = PRIYA.replace(
        "Uncertainties: none.",
        "**You said** (7 Nov): the pilot grew to 45,000.\n\nUncertainties: none.",
    )
    for path, text, version in (
        ("companies/northwind.md", grown, company.version),
        ("people/priya-shah.md", noted, person.version),
    ):
        fake_openai.reply(
            ToolCall(
                "UpdateRolodex",
                {
                    "action": "write",
                    "files": [{"path": path, "text": text, "version": version}],
                    "why": "the pilot grew",
                    "users_word": said,
                },
            )
        )
    fake_openai.reply("Both pages now say 45,000.")
    rpc.call(
        "page.ask", {"page": {"kind": "rolodex", "id": "companies/northwind.md"}, "text": said}
    )
    rpc.events_until_complete()
    assert read("people/priya-shah.md").text == noted  # pyright: ignore[reportOptionalMemberAccess] - the page was written above

    changes = rpc.call("rolodex.history", {"path": "companies/northwind.md"})["changes"]
    undone = rpc.call("rolodex.undo", {"change": changes[0]["id"]})

    assert set(undone["change"]["paths"]) == {"companies/northwind.md", "people/priya-shah.md"}
    assert read("companies/northwind.md").text == NORTHWIND  # pyright: ignore[reportOptionalMemberAccess] - the page was written above
    assert read("people/priya-shah.md").text == PRIYA  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def test_undo_from_history_closes_the_open_items_that_asks_work_added(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-07 a Fix's Undo put Priya's page back, but the Open items that Fix added
    ("Priya left Acme") stayed, and Atlas later asked where Priya is now."""
    from atlas.store import open_items
    from tests.api.open_item_writes import file_call

    person = read("people/priya-shah.md")
    assert person is not None
    said = "Priya moved to Globex as COO"
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {
                        "path": "people/priya-shah.md",
                        "text": PRIYA.replace("title: VP Sales", "title: COO"),
                        "version": person.version,
                    }
                ],
                "why": "Priya moved",
                "users_word": said,
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "northwind:new-contact",
                    "text": "Find Northwind's new contact now Priya left.",
                    "done_when": "Northwind's pilot has a contact again.",
                    "next": "Ask who took over from Priya.",
                    "waiting_on": "user",
                    "check_at": 4102444800,
                    "evidence": said,
                }
            ),
        )
    )
    fake_openai.reply("Updated her page, and I'll find Northwind's new contact.")
    rpc.call("page.ask", {"page": {"kind": "rolodex", "id": "people/priya-shah.md"}, "text": said})
    rpc.events_until_complete()
    with closing(connect()) as database:
        [item] = open_items.open_now(database)

    changes = rpc.call("rolodex.history", {"path": "people/priya-shah.md"})["changes"]
    rpc.call("rolodex.undo", {"change": changes[0]["id"]})

    with closing(connect()) as database:
        assert open_items.open_now(database) == []
        closed = open_items.get(database, item.id)
        assert closed is not None and closed.status == "not_applicable"
        assert "undid" in str(open_items.history(database, item.id)[-1]["evidence"])


def test_within_reach_is_someone_never_in_touch_tied_to_someone_who_is(rpc: Rpc) -> None:
    lena = (
        "---\nkind: person\nname: Lena Ito\nupdated: 2026-10-23\n---\n\n"
        "Co-founded Fabrikam with [[people/priya-shah]].\n\nUncertainties: none.\n"
    )
    write([Change("people/lena-ito.md", lena)], by="atlas", why="reading")

    assert rpc.call("rolodex.pages", {"reach": 4})["within_reach"] == [
        {
            "page": {"path": "people/lena-ito.md", "name": "Lena Ito"},
            "via": [{"path": "people/priya-shah.md", "name": "Priya Shah"}],
        }
    ]


def test_a_find_answers_its_pages_without_the_whole_within_reach(rpc: Rpc) -> None:
    # Audit 2026-11-16 (issue 08): every Find answer carried the whole Within reach, 340 KB of
    # a 342 KB answer for 5,000 people, which the app's Find never reads.
    lena = (
        "---\nkind: person\nname: Lena Ito\nupdated: 2026-10-23\n---\n\n"
        "Co-founded Fabrikam with [[people/priya-shah]].\n\nUncertainties: none.\n"
    )
    write([Change("people/lena-ito.md", lena)], by="atlas", why="reading")

    found = rpc.call("rolodex.pages", {"words": "lena", "reach": 4})

    assert [page["path"] for page in found["pages"]] == ["people/lena-ito.md"]
    assert found["within_reach"] == []
    assert len(rpc.call("rolodex.pages", {"reach": 4})["within_reach"]) == 1


def test_someone_the_user_doesnt_need_is_never_offered_within_reach(rpc: Rpc) -> None:
    lena = (
        "---\nkind: person\nname: Lena Ito\nrelationship: not_needed\nupdated: 2026-10-23\n---\n\n"
        "Co-founded Fabrikam with [[people/priya-shah]].\n\nUncertainties: none.\n"
    )
    write([Change("people/lena-ito.md", lena)], by="atlas", why="reading")

    assert rpc.call("rolodex.pages", {"reach": 4})["within_reach"] == []


def test_a_group_page_stays_out_of_the_apps_list_and_pages_until_the_app_shows_groups(
    rpc: Rpc,
) -> None:
    committee = (
        "---\nkind: group\nname: Northwind buying committee\nmembers: [people/priya-shah]\n"
        "updated: 2026-10-30\n---\n\n# Northwind buying committee\n\nUncertainties: none.\n"
    )
    write([Change("groups/northwind-buying-committee.md", committee)], by="atlas", why="reading")

    listed = rpc.call("rolodex.pages", {"tab": "all"})
    companies = rpc.call("rolodex.pages", {"tab": "companies"})
    pitches = rpc.call("rolodex.pages", {"tab": "pitches"})
    group = rpc.call("rolodex.page", {"path": "groups/northwind-buying-committee.md"})
    priya = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]

    shown = listed["pages"] + companies["pages"] + pitches["pages"]
    assert sorted(p["kind"] for p in shown) == ["company", "person", "person"]
    assert group["page"] is None
    assert [link["path"] for link in priya["linked_from"]] == ["companies/northwind.md"]
