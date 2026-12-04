"""What Atlas did over /ws: trail.list merges decided cards (a card that went with no figure is an
answer), routine runs, briefs, files, memory and Rolodex learning and inbox reads newest first, a
page at a time, with the Trail's counts and today's; trail.read marks rows seen. A chat reply is
not a record."""

import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from atlas.api import trail_handlers
from atlas.memory import log
from atlas.store import rolodex_envelopes
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.worth import Worth
from tests.api import trail_records as seed
from tests.api.rolodex_page_seeds import page
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]

NOW = time.time()
HOUR = 3600.0
PILOT = Worth(
    deal_id="deal-1",
    amount_cents=4_000_000,
    currency="USD",
    book="grow",
    basis="Acme pilot",
    how="Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on 3 Oct",
    source="HubSpot deal 18273645",
)
LENA = (
    "---\nkind: person\nname: Lena Ito\nupdated: 2026-10-23\n---\n\n# Lena Ito\n"
    "\nUncertainties: none.\n"
)
EMAIL = {
    "to": ["priya@acme.com"],
    "cc": [],
    "bcc": [],
    "subject": "Pilot terms",
    "body": "Hi Priya, the pilot terms are attached.",
    "thread_id": None,
    "attachments": [],
}


@pytest.fixture
def database() -> Iterator[Any]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def trail_now(monkeypatch: pytest.MonkeyPatch) -> float:
    now = datetime(2026, 12, 1, 0, 0, 6, tzinfo=UTC).timestamp()
    monkeypatch.setattr(trail_handlers, "time", SimpleNamespace(time=lambda: now))
    return now


def trail(rpc: Rpc, **params: Any) -> Json:
    return rpc.call("trail.list", params)


def by_id(page: Json) -> dict[str, Json]:
    return {record["id"]: record for record in page["records"]}


def test_a_card_that_went_out_is_did_with_what_went_whose_yes_and_its_worth(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, "Acme pilot", now=NOW - HOUR)
    seed.on_the_rolodex("Priya Shah", "priya@acme.com")
    card = seed.decided(database, session, "email.send", EMAIL, now=NOW - HOUR, worth=PILOT)

    record = by_id(trail(rpc))[f"card:{card}"]

    assert record["kind"] == "did"
    assert record["text"] == "Emailed Priya Shah: Pilot terms"
    assert record["out"] is True
    assert record["by"] == {"kind": "yes", "name": None}
    assert record["sent"] == {
        "to": ["Priya Shah"],
        "subject": "Pilot terms",
        "body": "Hi Priya, the pilot terms are attached.",
    }
    assert record["value"]["amount_cents"] == 4_000_000
    assert record["value"]["book"] == "grow"
    assert record["answer"] is False
    assert record["origin"] == "email_draft"
    assert record["link"] == {"to": "session", "id": session, "tab": None}
    assert record["seen"] is False


def test_an_emails_receipt_names_everyone_it_reached_by_to_cc_and_bcc(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, None, now=NOW - HOUR)
    seed.on_the_rolodex("Priya Shah", "priya@acme.com")
    copied = {**EMAIL, "to": ["sam@acme.com"], "cc": ["Priya@Acme.com"], "bcc": ["legal@acme.com"]}
    card = seed.decided(database, session, "email.send", copied, now=NOW - HOUR, worth=PILOT)

    record = by_id(trail(rpc))[f"card:{card}"]

    assert record["sent"]["to"] == ["sam@acme.com", "Priya Shah", "legal@acme.com"]
    assert record["text"] == "Emailed sam@acme.com and 2 more: Pilot terms"


def test_an_invite_only_on_the_reps_own_calendar_reached_no_one(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, None, now=NOW - HOUR)
    invite = {"action": "create", "title": "Focus", "start": "9", "end": "10"}
    with_rep = {**invite, "attendees": ["Dana@Northwind.io"]}  # The seeded card's own account.
    own = seed.decided(database, session, "calendar.change", with_rep, now=NOW - HOUR)

    records = by_id(trail(rpc))

    assert records[f"card:{own}"]["sent"]["to"] == []
    assert records[f"card:{own}"]["out"] is False


def test_a_meeting_card_says_what_its_yes_did_to_the_meeting(rpc: Rpc, database: Any) -> None:
    """The same word as its yes: a meeting someone else organized was declined, not cancelled,
    and an invite's answer says which answer."""
    session = seed.chat(database, None, now=NOW - HOUR)

    def meeting(title: str, action: str, **more: Any) -> Json:
        return {
            "title": title,
            "start": "9",
            "end": "10",
            "attendees": [],
            "action": action,
            **more,
        }

    cards = {
        "Cancelled “Globex review”": meeting("Globex review", "cancel"),
        "Declined “Contoso review”": meeting("Contoso review", "cancel", declines=True),
        "Accepted “Fabrikam intro”": meeting("Fabrikam intro", "respond", response="accepted"),
        "Declined “Initech call”": meeting("Initech call", "respond", response="declined"),
        "Said maybe to “Wingtip lunch”": meeting("Wingtip lunch", "respond", response="tentative"),
    }
    made = {
        said: seed.decided(database, session, "calendar.change", payload, now=NOW - HOUR)
        for said, payload in cards.items()
    }

    records = by_id(trail(rpc))

    assert {said: records[f"card:{card}"]["text"] for said, card in made.items()} == {
        said: said for said in cards
    }


def test_a_meeting_cards_record_carries_the_yes_its_card_said_and_an_email_none(
    rpc: Rpc, database: Any
) -> None:
    """Home's Result says that yes gone through ("Accepted"), never a fixed Booked."""
    session = seed.chat(database, None, now=NOW - HOUR)
    meeting: Json = {"title": "Fabrikam intro", "start": "9", "end": "10", "attendees": []}
    cards: dict[str, Json] = {
        "Book": {**meeting, "action": "create"},
        "Accept": {**meeting, "action": "respond", "response": "accepted"},
        "Decline": {**meeting, "action": "cancel", "declines": True},
    }
    made = {
        yes: seed.decided(database, session, "calendar.change", payload, now=NOW - HOUR)
        for yes, payload in cards.items()
    }
    email = seed.decided(database, session, "email.send", EMAIL, now=NOW - HOUR)

    records = by_id(trail(rpc))

    assert {yes: records[f"card:{card}"]["yes_word"] for yes, card in made.items()} == {
        yes: yes for yes in cards
    }
    assert records[f"card:{email}"]["yes_word"] is None


def test_a_failed_cards_problem_written_for_the_model_reads_to_the_user_as_its_card_does(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, None, now=NOW)
    problem = (
        "The user's Mac isn't reachable right now: it may be asleep, or Atlas isn't running on"
        " it. Nothing was sent. Tell the user they can try again once it's awake."
    )
    failed = seed.decided(
        database, session, "email.send", EMAIL, now=NOW, status="failed", problem=problem
    )

    records = by_id(trail(rpc))

    assert records[f"card:{failed}"]["detail"] == (
        "Didn't go: Your Mac isn't reachable right now: it may be asleep, or Atlas isn't running"
        " on it. Nothing was sent."
    )


def test_a_failed_cards_problem_wholly_for_the_model_reads_as_its_card_says_it(
    rpc: Rpc, database: Any
) -> None:
    # Live 2026-11-16: What Atlas did read "Didn't go: companies/brightwater.md: this change is
    # the user's word, so mark what they said on the line it adds: `**You said** (16 Nov): …`".
    session = seed.chat(database, None, now=NOW)
    refused = (
        "companies/brightwater.md: this change is the user's word, so mark what they said on the"
        " line it adds: `**You said** (16 Nov): …`, with the day they said it; a reading writes"
        " over a line without that mark."
    )
    delete = {"tool": "UpdateRolodex", "arguments": {"action": "write", "why": "the user's ask"}}
    failed = seed.decided(
        database, session, "tool.action", delete, now=NOW, status="failed", problem=refused
    )

    records = by_id(trail(rpc))

    assert records[f"card:{failed}"]["detail"] == "Didn't go, and nothing changed."


def test_a_card_with_no_deal_carries_no_figure_and_a_dismissed_one_isnt_on_the_trail(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, None, now=NOW)
    note = {"text": "Call Priya", "title": "Follow-ups", "folder": "", "account": "", "mac": "m"}
    noted = seed.decided(database, session, "notes.append", note, now=NOW - 2 * HOUR)
    dismissed = seed.decided(database, session, "email.send", EMAIL, now=NOW, status="dismissed")
    failed = seed.decided(
        database, session, "email.send", EMAIL, now=NOW - HOUR, status="failed", problem="Bounced"
    )

    records = by_id(trail(rpc))

    assert records[f"card:{noted}"]["value"] is None
    # A card that went with no money to point to is an answer, its tag on Needs you.
    assert records[f"card:{noted}"]["answer"] is True
    assert records[f"card:{noted}"]["out"] is False  # The rep's own notes reach no one.
    assert records[f"card:{noted}"]["text"] == "Added to your note “Follow-ups”"
    assert f"card:{dismissed}" not in records
    assert records[f"card:{failed}"]["detail"] == "Didn't go: Bounced"
    assert records[f"card:{failed}"]["out"] is False
    assert records[f"card:{failed}"]["value"] is None
    assert records[f"card:{failed}"]["answer"] is False


def test_a_routines_card_the_user_sent_goes_on_their_yes_and_its_runs_are_listed(
    rpc: Rpc, database: Any
) -> None:
    recap = seed.routine(database, "Friday recap", now=NOW - 48 * HOUR)
    run = seed.routine_run(database, recap, now=NOW - 3 * HOUR, result="Two deals moved.")
    slack: Json = {
        "workspace": "Northwind",
        "workspace_address": "northwind.slack.com",
        "destination": {
            "channel_id": "C1",
            "label": "#team",
            "kind": "channel",
            "shared": False,
            "members": None,
        },
        "thread": None,
        "text": "Week 41: two deals moved.",
        "markup": "",
        "files": [],
        "warnings": [],
    }
    posted = "https://northwind.slack.com/archives/C1/p1"
    card = seed.decided(
        database, run.session_id, "slack.send", slack, now=NOW - 2 * HOUR, task=run, link=posted
    )
    failed = seed.decided(
        database, run.session_id, "slack.send", slack, now=NOW - HOUR, status="failed", link=posted
    )

    records = by_id(trail(rpc))

    # The routine drafted it, but the user's yes sent it (live 2026-11-03 a routine's draft sent
    # on a spoken yes read "By your Weekly prospects routine").
    assert records[f"card:{card}"]["by"] == {"kind": "yes", "name": None}
    # A routine's card leaves Home once it goes: its receipt opens what it did in its app.
    assert records[f"card:{card}"]["opens"] == {"url": posted, "app": "Slack"}
    assert records[f"card:{failed}"]["opens"] is None
    assert records[f"card:{card}"]["text"] == "Messaged #team in Slack"
    assert records[f"card:{card}"]["sent"]["body"] == "Week 41: two deals moved."
    ran = records[f"run:{run.id}"]
    assert (ran["kind"], ran["text"], ran["detail"]) == ("did", "Friday recap", "Two deals moved.")
    assert ran["by"] == {"kind": "routine", "name": "Friday recap"}
    assert ran["link"] == {"to": "routines", "id": None, "tab": None}


def test_a_routine_run_that_ended_on_a_card_says_the_cards_words_and_opens_it(
    rpc: Rpc, database: Any
) -> None:
    # Live 2026-10-20 a routine's run row said nothing: its words were on its card, not its task.
    inbox = seed.routine(database, "Daily inbox update", now=NOW - 48 * HOUR)
    run = seed.routine_run(database, inbox, now=NOW - HOUR, result="")
    database.execute(
        "INSERT INTO execution_cards (task_id, routine_id, title, scheduled_at, communication)"
        " VALUES (?, ?, ?, ?, ?)",
        (run.id, inbox, "Today's inbox", NOW - HOUR, "10 emails arrived in your inbox today."),
    )
    database.commit()

    ran = by_id(trail(rpc))[f"run:{run.id}"]

    assert (ran["text"], ran["detail"]) == (
        "Today's inbox",
        "10 emails arrived in your inbox today.",
    )
    assert ran["link"] == {"to": "card", "id": run.id, "tab": None}


def test_a_card_kept_in_an_older_shape_stays_on_the_trail_with_nothing_to_open(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, None, now=NOW - HOUR)
    older: Json = {
        "workspace": "Northwind",
        "workspace_address": "northwind.slack.com",
        # Before a destination said how many people are in it.
        "destination": {"channel_id": "C1", "label": "#team", "kind": "channel", "shared": False},
        "thread": None,
        "text": "Week 40: one deal moved.",
        "markup": "",
        "files": [],
        "warnings": [],
    }
    link = "https://northwind.slack.com/archives/C1/p0"
    card = seed.decided(database, session, "slack.send", older, now=NOW - HOUR, link=link)

    record = by_id(trail(rpc))[f"card:{card}"]

    assert record["text"] == "Messaged #team in Slack"
    assert record["opens"] is None


def test_a_tool_action_that_went_has_no_empty_words_to_show(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, None, now=NOW - HOUR)
    issue: Json = {
        "tool": "CreateLinearIssue",
        "arguments": {"request_id": "r1", "fields": {"title": "SSO plan", "teamId": "team-1"}},
        "evidence": None,
        "device_id": None,
        "context": None,
        "names": {},
    }
    card = seed.decided(database, session, "tool.action", issue, now=NOW - HOUR)

    record = by_id(trail(rpc))[f"card:{card}"]

    assert record["sent"] is None


# The user, 2026-11-06: every chat reply was an "Answered" row and one of the month's answers. An
# answer is a card's tag, Grow and Save's no-money twin, so chat replies aren't records at all.
def test_a_chat_reply_is_no_record_and_a_card_with_no_money_is_an_answer(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, "Acme", now=NOW - HOUR)
    asked = seed.ran(
        database, session, "Who signs off on Acme's renewal?", now=NOW - HOUR, result="Priya does."
    )
    plain = seed.decided(database, session, "email.send", EMAIL, now=NOW)
    priced = seed.decided(database, session, "email.send", EMAIL, now=NOW - HOUR, worth=PILOT)

    records = by_id(trail(rpc))

    assert f"answer:{asked.id}" not in records
    assert not any(record["text"].startswith("Answered") for record in records.values())
    assert records[f"card:{plain}"]["answer"] is True
    assert records[f"card:{priced}"]["answer"] is False


def test_the_answers_are_the_ones_the_month_line_counts(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    # The month line counts the engine clock's month, so the work is done then, not today.
    now = clock().timestamp()
    session = seed.chat(database, None, now=now)
    seed.ran(database, session, "Who is Priya?", now=now, result="Acme's buyer.")
    seed.decided(database, session, "email.send", EMAIL, now=now)
    seed.decided(database, session, "email.send", EMAIL, now=now, worth=PILOT)
    seed.decided(database, session, "email.send", EMAIL, now=now, status="dismissed")
    recap = seed.routine(database, "Friday recap", now=now)
    seed.routine_run(database, recap, now=now, result="Done.")

    answered = [r for r in trail(rpc)["records"] if r["answer"]]

    month = clock().strftime("%Y-%m")
    assert len(answered) == rpc.call("worth.tally", {"month": month})["answers"] == 1


def test_the_month_line_counts_the_month_under_way_by_default(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    session = seed.chat(database, None, now=now)
    seed.decided(database, session, "email.send", EMAIL, now=now)
    seed.decided(database, session, "email.send", EMAIL, now=now - 31 * 24 * HOUR)

    tally = rpc.call("worth.tally")

    assert (tally["month"], tally["answers"]) == ("2026-10", 1)


def test_briefs_and_files_are_made_and_a_brief_being_written_leads(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, "Territory research", now=NOW - 3 * HOUR)
    written = seed.brief(
        database, "Two renewals need you", now=NOW - 2 * HOUR, body="# Brief\n*Acme* **first**."
    )
    writing = seed.brief(database, "Tomorrow", now=NOW - 5 * HOUR, body="", status="running")
    file_id = seed.published(database, session, "territory.pdf", now=NOW - HOUR)

    page = trail(rpc)

    assert page["records"][0]["id"] == f"doc:{writing}"
    assert page["records"][0]["live"] == "writing"
    records = by_id(page)
    assert records[f"doc:{written}"]["detail"] == "Morning brief · Acme first."
    assert records[f"doc:{written}"]["link"] == {"to": "document", "id": written, "tab": None}
    assert records[f"doc:{written}"]["origin"] == "document:morning"
    made = records[f"file:{file_id}"]
    assert (made["kind"], made["text"]) == ("made", "territory.pdf")
    assert made["detail"] == "PDF · from “Territory research”"
    assert made["link"] == {"to": "file", "id": file_id, "tab": None}


def test_a_doc_and_a_canvas_are_named_by_their_titles_not_their_file_names(
    rpc: Rpc, database: Any
) -> None:
    # Live 2026-11-07 a plan read "Acme — plan to a signed contract by 10 December.doc.md".
    session = seed.chat(database, "Acme plan", now=NOW - 3 * HOUR)
    doc = seed.published(database, session, "Acme plan.doc.md", now=NOW - HOUR, kind="doc")
    canvas = seed.published(database, session, "Pipeline.canvas.tsx", now=NOW - HOUR, kind="canvas")

    records = by_id(trail(rpc))

    assert records[f"file:{doc}"]["text"] == "Acme plan"
    assert records[f"file:{doc}"]["detail"] == "Doc · from “Acme plan”"
    assert records[f"file:{canvas}"]["text"] == "Pipeline"
    assert records[f"file:{canvas}"]["detail"] == "Canvas · from “Acme plan”"


def test_what_atlas_learned_comes_from_the_memory_log_and_the_rolodexs_pages(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, "Territory", now=NOW)
    seed.remembered("Dana covers the Nordics.", session_id=session)
    for n in range(5):
        seed.on_the_rolodex(f"Person {n}", f"p{n}@acme.com")
    # The user's own word on a page is theirs, not something Atlas learned.
    write(
        [Change("people/lena-ito.md", LENA)],
        by="user",
        why="the user's word",
        users_word="Lena is an advisor",
    )

    records = by_id(trail(rpc))

    memory = [r for r in records.values() if r["id"].startswith("memory:")]
    assert [(m["kind"], m["text"], m["detail"]) for m in memory] == [
        ("learned", "Dana covers the Nordics.", "From your chat “Territory”")
    ]
    assert memory[0]["link"] == {"to": "memory", "id": None, "tab": "learned"}
    people = sorted(
        (r["text"], r["detail"]) for r in records.values() if r["id"].startswith("rolodex:")
    )
    assert people == [
        ("Updated 2 more pages", "Person 1, Person 0"),
        ("Updated Person 2's page", "In your Rolodex"),
        ("Updated Person 3's page", "In your Rolodex"),
        ("Updated Person 4's page", "In your Rolodex"),
    ]
    # What Atlas did sums them in words by what each is and how many pages it stands for.
    assert memory[0]["origin"] == "memory"
    pages = [r for r in records.values() if r["id"].startswith("rolodex:")]
    assert {r["origin"] for r in pages} == {"rolodex"}
    assert sum(r["covers"] for r in pages) == 5


def test_a_page_atlas_named_by_an_address_shows_the_persons_name(rpc: Rpc, database: Any) -> None:
    # Live 2026-11-04 Behind the scenes read "Updated <someone>@gmail.com's page".
    page("people/pranita.md", name="pranita@example.com", handles=["pranita@example.com"])
    page("people/utkarsh.md", name="utkarsh@example.com", handles=["utkarsh@example.com"])
    mail = save_connection(
        database, provider="google", address="dana@acme.com", name="Dana", scopes=(), now=NOW
    )
    rolodex_envelopes.read_of(
        database, mail.id, "mail", connected_at=NOW, reads_back_to=NOW - 86400
    )
    rolodex_envelopes.read_back(
        database,
        mail.id,
        "mail",
        [
            rolodex_envelopes.Item(
                "email",
                "m1",
                "t1",
                NOW - HOUR,
                "Hello",
                "pranita@example.com",
                False,
                (("pranita@example.com", "Pranita Harpale", "from"),),
            )
        ],
        cursor=None,
        reached=NOW - 86400,
        done=True,
        now=NOW,
    )

    records = by_id(trail(rpc))

    said = sorted(r["text"] for r in records.values() if r["id"].startswith("rolodex:"))
    assert said == ["Updated Pranita Harpale's page", "Updated utkarsh's page"]


def test_a_result_of_atlass_own_work_says_what_started_it(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, None, now=NOW, source="job")
    check = seed.ran(database, session, "Check the open item", now=NOW - HOUR, trigger="job")
    database.execute(
        "INSERT INTO execution_cards (task_id, title, scheduled_at, origin_kind, communication)"
        " VALUES (?, 'Renewal follow-up', ?, 'check', 'Priya hasn''t replied yet.')",
        (check.id, NOW - HOUR),
    )
    database.commit()

    result = by_id(trail(rpc))[f"result:{check.id}"]

    assert (result["text"], result["origin"]) == ("Renewal follow-up", "atlas:check")


def test_memory_lines_read_where_they_came_from_as_what_atlas_knows_says_and_undo_isnt_learned(
    rpc: Rpc, database: Any
) -> None:
    compose = seed.chat(database, None, now=NOW, source="compose")
    seed.remembered("Prefers: short emails.", session_id=compose)
    log.append("user", [("add", "I sell to CFOs.", None)], session_id=None, source="told")
    log.append("user", [("remove", "Works Fridays.", None)], session_id=None, source="forgotten")
    log.append("user", [("add", "Works Fridays.", None)], session_id=None, source="undone")

    memory = [r for r in trail(rpc)["records"] if r["id"].startswith("memory:")]

    assert sorted((m["text"], m["detail"]) for m in memory) == [
        ("I sell to CFOs.", "You told Atlas"),
        ("Prefers: short emails.", "From Compose"),
    ]


def test_a_memory_line_about_the_user_reads_as_you_as_what_atlas_knows_shows_it(
    rpc: Rpc, database: Any
) -> None:
    session = seed.chat(database, "Territory", now=NOW)
    seed.remembered("The user covers the Nordics.", session_id=session)

    memory = [r for r in trail(rpc)["records"] if r["id"].startswith("memory:")]

    assert [m["text"] for m in memory] == ["You cover the Nordics."]


def test_the_rolodexs_readings_show_as_a_run_a_day_and_outcome(rpc: Rpc, database: Any) -> None:
    seed.readings(database, True, True, False, day="2026-10-22", at=NOW - 2 * HOUR)

    runs = [r for r in trail(rpc)["records"] if r["id"].startswith("inbox:")]

    assert [(r["id"], r["text"], r["detail"], r["run"]) for r in runs] == [
        (
            "inbox:2026-10-22:failed",
            "Couldn't read what's new into your Rolodex",
            "Tried once",
            {"status": "failed", "count": 1},
        ),
        (
            "inbox:2026-10-22:ok",
            "Read what's new into your Rolodex",
            "Checked 2 times",
            {"status": "success", "count": 2},
        ),
    ]
    assert all(r["by"] == {"kind": "own", "name": None} for r in runs)
    assert runs[1]["origin"] == "inbox-sweep"


def test_pages_go_back_newest_first_without_repeating_a_record(
    rpc: Rpc, database: Any, trail_now: float
) -> None:
    session = seed.chat(database, None, now=trail_now)
    cards = [
        seed.decided(
            database,
            session,
            "email.send",
            {**EMAIL, "subject": f"Note {n}"},
            now=trail_now - n * HOUR,
        )
        for n in range(5)
    ]

    first = trail(rpc, limit=2)
    second = trail(rpc, limit=2, before=first["next"])
    third = trail(rpc, limit=2, before=second["next"])

    ids = [r["id"] for page in (first, second, third) for r in page["records"]]
    assert ids == [f"card:{card}" for card in cards]
    assert third["next"] is None
    assert first["counts"] == {"made": 0, "did": 5, "learned": 0}
    assert first["today"]["did"] == 1


def test_the_month_line_counts_the_whole_month_whatever_page_or_words_were_read(
    rpc: Rpc, database: Any, trail_now: float
) -> None:
    session = seed.chat(database, None, now=trail_now)
    for n in range(3):
        seed.decided(database, session, "email.send", EMAIL, now=trail_now - n)
    seed.decided(database, session, "email.send", EMAIL, now=trail_now - 40 * 24 * HOUR)

    first = trail(rpc, limit=1)
    found = trail(rpc, words="nothing matches this")

    month = [{"by": {"kind": "yes", "name": None}, "count": 3}]
    assert len(first["records"]) == 1
    assert (first["month"], found["month"]) == (month, month)


def test_words_and_kind_narrow_the_trail_but_not_its_counts(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, None, now=NOW)
    to_globex = {**EMAIL, "to": ["leo@globex.example"], "subject": "Intro", "body": "Hi Leo."}
    acme = seed.decided(database, session, "email.send", EMAIL, now=NOW)
    seed.decided(database, session, "email.send", to_globex, now=NOW - HOUR)
    seed.remembered("Priya decides renewals.", session_id=None)

    found = trail(rpc, words="ACME")
    learned = trail(rpc, kind="learned")

    assert [r["id"] for r in found["records"]] == [f"card:{acme}"]
    assert found["counts"] == {"made": 0, "did": 2, "learned": 1}
    assert [r["text"] for r in learned["records"]] == ["Priya decides renewals."]


def test_read_rows_stop_being_raised(rpc: Rpc, database: Any) -> None:
    session = seed.chat(database, None, now=NOW)
    new = seed.decided(database, session, "email.send", EMAIL, now=NOW)
    old = seed.decided(database, session, "email.send", EMAIL, now=NOW - 8 * 24 * HOUR)

    rpc.call("trail.read", {"ids": [f"card:{new}"]})

    records = by_id(trail(rpc))
    assert records[f"card:{new}"]["seen"] is True
    # A row older than a week counts as seen.
    assert records[f"card:{old}"]["seen"] is True
    with pytest.raises(RpcError):
        rpc.call("trail.read", {"ids": []})


def test_an_unreadable_memory_log_is_named_and_the_rest_still_reads(
    rpc: Rpc, database: Any, isolated_home: Any
) -> None:
    session = seed.chat(database, None, now=NOW)
    card = seed.decided(database, session, "email.send", EMAIL, now=NOW)
    log = isolated_home / "memories" / "changes.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(b"\xff\xfe broken")

    page = trail(rpc)

    assert page["unreadable"] == ["learned"]
    assert [r["id"] for r in page["records"]] == [f"card:{card}"]


def test_the_llm_wikis_own_log_never_shows(rpc: Rpc, database: Any) -> None:
    database.execute(
        "INSERT INTO llm_wiki_log (at, what, detail) VALUES (?, 'page_made', 'Acme pricing')",
        (NOW,),
    )
    database.commit()

    assert trail(rpc)["records"] == []
