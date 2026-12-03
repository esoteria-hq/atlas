"""What a month's work is worth: only cards that went out in the rep's month count, each deal once
at the amount kept with its newest card that went out, each book and currency summed on its own;
a routine's worth is the same over the cards its runs proposed; and the answers are the cards that
went in the month with no Grow or Save figure, a chat reply none."""

import sqlite3
import uuid
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pytest

from atlas.approvals.card_worth import say
from atlas.store import card_worth
from atlas.store.approvals import create_card, dismiss, finish, start_sending
from atlas.store.month_worth import Figure, Month, answers, month_of, went_out
from atlas.store.sessions import create_session
from atlas.store.worth import Book, Worth

KOLKATA = ZoneInfo("Asia/Kolkata")
OCTOBER = month_of("2026-10", now=0, zone=UTC)


def on(day: int, hour: int = 12, *, month: int = 10) -> float:
    return datetime(2026, month, day, hour, tzinfo=UTC).timestamp()


def session(database: sqlite3.Connection, source: str = "chat") -> str:
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source=source, model="gpt-5", now=on(1))  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
    return session_id


def card(
    database: sqlite3.Connection,
    session_id: str,
    *,
    deal: str | None,
    cents: int = 4_000_000,
    book: Book = "grow",
    currency: str = "USD",
    decided: float = on(9),
    ends: Literal["sent", "failed", "dismissed", "pending"] = "sent",
    said: int | None = None,
) -> str:
    """An email card worth `deal` at `cents` when it names one, with the rep's own figure `said`
    when given, ended as `ends`."""
    made = create_card(
        database,
        session_id=session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="rowan@example.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi"},
        summary="Email to priya@acme.com: Pilot",
        now=decided - 60,
    )
    if deal is not None:
        worth = Worth(deal, cents, currency, book, deal.capitalize(), "how", None)
        card_worth.keep(database, made.id, worth, now=decided - 60)
    if said is not None:
        # A figure said on a card with no deal names its currency, since none is assumed.
        named = None if deal is not None else currency
        say(database, made, said, currency=named, book=None, now=decided - 30)
    if ends == "dismissed":
        dismiss(database, made.id, now=decided)
    elif ends != "pending":
        start_sending(database, made.id, made.payload, now=decided)
        finish(database, made.id, ends)
    return made.id


def task(
    database: sqlite3.Connection,
    session_id: str,
    *,
    trigger: str = "chat",
    status: str = "completed",
    finished: float = on(9),
    parent: str | None = None,
    superseded: bool = False,
) -> str:
    task_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO tasks (id, session_id, message_id, instruction, trigger, toolset, parent_id,"
        " status, superseded, created_at, updated_at) VALUES (?, ?, 0, 'Ask', ?, 'chat', ?, ?, ?,"
        " ?, ?)",
        (task_id, session_id, trigger, parent, status, superseded, finished - 30, finished),
    )
    database.commit()
    return task_id


def routine(database: sqlite3.Connection, routine_id: str, *runs: str) -> None:
    database.execute(
        "INSERT INTO routines (id, name, instruction, schedule, timezone, created_at)"
        " VALUES (?, ?, 'Follow up', '0 9 * * *', 'UTC', 0)",
        (routine_id, routine_id),
    )
    database.executemany(
        "INSERT INTO routine_runs VALUES (?, ?, ?, ?, NULL)",
        [(routine_id, run, on(1), uuid.uuid4().hex) for run in runs],
    )
    database.commit()


def amounts(figures: list[Figure]) -> list[tuple[str, str, int]]:
    return [(f.book, f.currency, f.amount_cents) for f in figures]


def test_months_are_the_reps_calendar_months_in_their_zone() -> None:
    late_on_the_31st_in_utc = datetime(2026, 10, 31, 20, tzinfo=UTC).timestamp()

    november = month_of(None, now=late_on_the_31st_in_utc, zone=KOLKATA)

    assert november.label == "2026-11"
    assert november.start == datetime(2026, 11, 1, tzinfo=KOLKATA).timestamp()
    assert month_of("2026-12", now=0, zone=UTC).end == datetime(2027, 1, 1, tzinfo=UTC).timestamp()
    with pytest.raises(ValueError, match="isn't a month"):
        month_of("2026-13", now=0, zone=UTC)


def test_only_cards_that_went_out_in_the_month_count(database: sqlite3.Connection) -> None:
    chat = session(database)
    card(database, chat, deal="acme", cents=4_000_000)
    card(database, chat, deal="globex", cents=900_000, ends="failed")
    card(database, chat, deal="initech", cents=700_000, ends="dismissed")
    card(database, chat, deal="hooli", cents=500_000, ends="pending")
    card(database, chat, deal="umbrella", cents=300_000, decided=on(30, month=9))
    card(database, chat, deal=None)

    assert amounts(went_out(database, OCTOBER)) == [("grow", "USD", 4_000_000)]


def test_each_deal_counts_once_at_the_amount_of_its_newest_card(
    database: sqlite3.Connection,
) -> None:
    chat = session(database)
    card(database, chat, deal="acme", cents=4_000_000, decided=on(5))
    card(database, chat, deal="acme", cents=5_000_000, decided=on(12))
    card(database, chat, deal="globex", cents=640_000, book="save")

    [grow, save] = went_out(database, OCTOBER)

    assert (grow.book, grow.amount_cents, grow.basis) == ("grow", 5_000_000, "Acme")
    assert grow.how == (
        "Acme $50,000, from 2 drafts that went out; each deal counted once, at its latest amount"
    )
    assert (save.book, save.amount_cents, save.basis) == ("save", 640_000, "Globex")


def test_the_reps_figure_is_its_deals_amount_and_one_with_no_deal_counts_on_its_own(
    database: sqlite3.Connection,
) -> None:
    chat = session(database)
    card(database, chat, deal="acme", cents=4_000_000, said=3_000_000, decided=on(5))
    card(database, chat, deal="globex", cents=640_000, said=900_000, decided=on(5))
    card(database, chat, deal="globex", cents=640_000, decided=on(12))
    card(database, chat, deal=None, said=200_000)
    card(database, chat, deal=None, said=100_000)

    [grow] = went_out(database, OCTOBER)

    # Acme at the rep's $30,000, Globex at its newest card's $6,400 and each answer the rep
    # priced on its own.
    assert grow.amount_cents == 3_000_000 + 640_000 + 200_000 + 100_000
    assert grow.how.startswith("Acme $30,000, Globex $6,400, your figure $2,000 and your figure")


def test_a_currency_is_never_added_to_another(database: sqlite3.Connection) -> None:
    chat = session(database)
    card(database, chat, deal="acme", cents=4_000_000)
    card(database, chat, deal="initech", cents=1_000_000)
    card(database, chat, deal="siemens", cents=1_200_000, currency="EUR")
    card(database, chat, deal="nestle", cents=900_000, currency="CHF", book="save")

    figures = went_out(database, OCTOBER)

    assert amounts(figures) == [
        ("grow", "USD", 5_000_000),
        ("save", "CHF", 900_000),
        ("grow", "EUR", 1_200_000),
    ]
    assert figures[0].basis == "Acme and Initech"


def test_the_month_follows_the_reps_zone(database: sqlite3.Connection) -> None:
    chat = session(database)
    # 9 pm in UTC on 31 October is 2:30 am on 1 November in Kolkata.
    card(database, chat, deal="acme", decided=on(31, 21))
    in_kolkata = month_of("2026-10", now=0, zone=KOLKATA)

    assert went_out(database, OCTOBER) != []
    assert went_out(database, in_kolkata) == []


def test_a_routines_worth_counts_only_the_cards_its_runs_proposed(
    database: sqlite3.Connection,
) -> None:
    run_session, child_session, chat = (
        session(database, "job"),
        session(database, "job"),
        session(database),
    )
    run = task(database, run_session, trigger="job")
    child = task(database, child_session, trigger="job", parent=run)
    routine(database, "follow-ups", run)
    card(database, run_session, deal="acme", cents=4_000_000)
    card(database, child_session, deal="globex", cents=640_000, book="save")
    card(database, chat, deal="initech", cents=1_000_000)
    assert child

    assert amounts(went_out(database, OCTOBER, routine_id="follow-ups")) == [
        ("grow", "USD", 4_000_000),
        ("save", "USD", 640_000),
    ]
    routine(database, "quiet")
    assert went_out(database, OCTOBER, routine_id="quiet") == []


def test_every_routines_worth_counts_a_deal_once_including_routines_switched_off(
    database: sqlite3.Connection,
) -> None:
    mornings, evenings, chat = session(database, "job"), session(database, "job"), session(database)
    routine(database, "mornings", task(database, mornings, trigger="job"))
    routine(database, "evenings", task(database, evenings, trigger="job"))
    database.execute("UPDATE routines SET enabled = 0 WHERE id = 'evenings'")
    card(database, mornings, deal="acme", cents=4_000_000, decided=on(9))
    card(database, evenings, deal="acme", cents=5_000_000, decided=on(10))
    card(database, chat, deal="globex", cents=1_000_000)

    assert amounts(went_out(database, OCTOBER, every_routine=True)) == [("grow", "USD", 5_000_000)]


# The user, 2026-11-06: "25 answers" counted every chat turn. An answer is a card whose tag reads
# Answer: it went, with no money to point to.
def test_answers_are_the_cards_that_went_with_no_figure(database: sqlite3.Connection) -> None:
    chat, job = session(database), session(database, "job")
    card(database, chat, deal=None)
    card(database, job, deal=None, decided=on(20))
    card(database, chat, deal="acme")
    card(database, chat, deal=None, said=50_000)
    card(database, chat, deal=None, ends="failed")
    card(database, chat, deal=None, ends="dismissed")
    card(database, chat, deal=None, ends="pending")
    card(database, chat, deal=None, decided=on(30, month=9))
    # A chat reply is no answer.
    task(database, chat)
    task(database, chat, trigger="compose")

    assert answers(database, OCTOBER) == 2


# verify-atlas J1 case 2: a Rolodex delete's receipt said "it counts in the month's answers".
def test_a_card_that_changed_only_what_the_user_keeps_with_atlas_is_no_answer(
    database: sqlite3.Connection,
) -> None:
    chat = session(database)
    cards: list[tuple[str, dict[str, Any]]] = [
        ("tool.action", {"tool": "UpdateRolodex", "arguments": {"action": "forget"}}),
        ("tool.action", {"tool": "rolodex_forget", "arguments": {}}),
        ("skill.save", {"action": "save", "name": "renewal-summary"}),
        ("tool.action", {"tool": "CreateLinearIssue", "arguments": {}}),
    ]
    for kind, payload in cards:
        made = create_card(
            database,
            session_id=chat,
            tool_call_id=uuid.uuid4().hex,
            connection_id=None,
            account="Atlas",
            kind=kind,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
            payload=payload,
            summary="A change",
            now=on(9) - 60,
        )
        start_sending(database, made.id, made.payload, now=on(9))
        finish(database, made.id, "sent")

    # Only the Linear issue answered anyone.
    assert answers(database, OCTOBER) == 1


def test_an_empty_month_is_worth_nothing_and_answers_nothing(database: sqlite3.Connection) -> None:
    empty = Month("2026-10", OCTOBER.start, OCTOBER.end)

    assert went_out(database, empty) == []
    assert answers(database, empty) == 0
