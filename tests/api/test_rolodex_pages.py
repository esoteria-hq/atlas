"""The Rolodex's pages over /ws as the app reads them."""

from contextlib import closing
from datetime import date
from typing import Any, get_args

import pytest

from atlas.api.contracts.rolodex_pages import Relationship, RolodexTab
from atlas.api.rolodex_pages import tab_of
from atlas.store.db import connect
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_people import with_top_block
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
        "open_deal": {
            "name": "Pilot",
            "amount": 30000.0,
            "currency": "USD",
            "stage": "negotiating",
            "close": None,
            "last_touch": "2026-10-22",
        },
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
        "going_on": False,
        "reached_back_to": None,
        "people_left": None,
        "stopped_by": None,
    }
    assert listed["within_reach"] == []
    assert listed["more"] is False
    assert [p["path"] for p in rpc.call("rolodex.pages", {"words": "vp sales"})["pages"]] == [
        "people/priya-shah.md"
    ]


def _prospect(slug: str, name: str, company: str, last_touch: str | None) -> Change:
    touch = f"last_touch: {last_touch}\n" if last_touch else ""
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\ncompany: companies/{company}\n"
        f"relationship: prospect\n{touch}updated: 2026-10-23\n---\n\nUncertainties: none.\n",
    )


def test_the_pipeline_says_each_open_deals_stage_close_and_when_its_people_were_last_in_touch(
    rpc: Rpc,
) -> None:
    fieldline = (
        "---\nkind: company\nname: Fieldline\ndeals:\n"
        "  - {name: Rollout, stage: meeting, amount: 52000, currency: USD, close: 2026-12-20,"
        " people: [people/ana-ruiz, people/ben-ode]}\n"
        "  - {name: Old pilot, stage: won, amount: 90000, currency: USD,"
        " people: [people/ana-ruiz]}\n"
        "updated: 2026-10-23\n---\n\nUncertainties: none.\n"
    )
    keel = (
        "---\nkind: company\nname: Keel\ndeals:\n"
        "  - {name: Trial, stage: replied, amount: 8000, currency: GBP}\n"
        "updated: 2026-10-23\n---\n\nUncertainties: none.\n"
    )
    write(
        [
            Change("companies/fieldline.md", fieldline),
            Change("companies/keel.md", keel),
            _prospect("ana-ruiz", "Ana Ruiz", "fieldline", "2026-10-01"),
            _prospect("ben-ode", "Ben Ode", "fieldline", "2026-10-20"),
            _prospect("dan-keel", "Dan Keel", "keel", None),
        ],
        by="atlas",
        why="reading",
    )

    rows = rpc.call("rolodex.pages", {"tab": "pipeline"})["pages"]

    deals = {row["path"]: row["open_deal"] for row in rows}
    rollout = {
        "name": "Rollout",
        "amount": 52000.0,
        "currency": "USD",
        "stage": "meeting",
        "close": "2026-12-20",
        "last_touch": "2026-10-20",
    }
    assert deals == {
        "people/ana-ruiz.md": rollout,
        "people/ben-ode.md": rollout,
        "people/priya-shah.md": {
            "name": "Pilot",
            "amount": 30000.0,
            "currency": "USD",
            "stage": "negotiating",
            "close": None,
            "last_touch": "2026-10-22",
        },
        "people/dan-keel.md": {
            "name": "Trial",
            "amount": 8000.0,
            "currency": "GBP",
            "stage": "replied",
            "close": None,
            "last_touch": None,
        },
    }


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

    assert page["entry"]["open_deal"] == row["open_deal"]
    assert row["open_deal"]["last_touch"] == "2026-10-22"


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


def test_find_reports_cutoff_before_dropping_hidden_groups(rpc: Rpc) -> None:
    words = "Tern Prism"
    deal = "deals/tern-prism"
    company = "companies/tern-prism-fixture"

    def page(path: str, kind: str, name: str, body: str = "", **fields: Any) -> Change:
        top = {"kind": kind, "name": name, "updated": date(2026, 10, 30), **fields}
        return Change(path + ".md", with_top_block(top, f"\n# {name}\n\n{body}\n"))

    write(
        [
            page(deal, "deal", words, company=company, deal=words),
            page(
                company,
                "company",
                "Tern Prism Fixture",
                deals=[{"name": words, "page": deal, "stage": "negotiating"}],
            ),
            *(
                page(
                    f"groups/tern-prism-{n}",
                    "group",
                    f"Group {n} Tern Prism Extra",
                    members=["people/priya-shah"],
                )
                for n in range(198)
            ),
        ],
        by="atlas",
        why="seed Find results",
        from_code=True,
    )
    complete = rpc.call("rolodex.pages", {"words": words, "limit": 200})
    assert [p["path"] for p in complete["pages"]] == [deal + ".md", company + ".md"]
    assert complete.pop("find_complete") is True
    assert complete["more"] is False

    write(
        [
            page(
                "companies/tern-prism-duplicate", "company", words, "Synthetic filler words. " * 350
            )
        ],
        by="atlas",
        why="seed an exact title beyond the cutoff",
        from_code=True,
    )
    capped = rpc.call("rolodex.pages", {"words": words, "limit": 200})
    assert capped.pop("find_complete") is False
    assert capped == complete
    assert "find_complete" not in rpc.call("rolodex.pages", {"tab": "companies", "limit": 1})
    assert "find_complete" not in rpc.call("rolodex.pages", {"named": ["Priya Shah"]})
    no_match = rpc.call("rolodex.pages", {"words": "Tern Unmatchedword", "limit": 1})
    assert no_match["pages"] == []
    assert no_match["find_complete"] is True
