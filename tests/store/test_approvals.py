"""The approvals table once it takes Slack messages, the Mac's cards, CRM changes, launch cards
for any app, Finance cards and Sales quotes: the cards made before it was rebuilt keep everything
they had (a spend its outcome, how a card was decided), a Slack card is kept with the link to what
it posted, and every kind of card fits whichever rebuild ran last. The app launches' rebuild keeps
every card and what names one in either arrival order, and one that fails leaves every card as it
was. A card made before its tool was renamed reads with the tool's name now."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, get_args

import pytest

from atlas.card_kinds import CardKind
from atlas.store.approvals import (
    cards_of_session,
    create_card,
    finish,
    start_sending,
)
from atlas.store.db import MIGRATIONS, migrate, open_database

SLACK = "202610101200_approvals_take_slack_messages.sql"
EMAIL = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Thursday works."}
PROPOSED = {**EMAIL, "body": "Hi"}


def test_cards_made_before_slack_are_kept_when_the_table_is_rebuilt(tmp_path: Path) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < SLACK:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.executemany(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, proposed_payload, summary, status, problem, result_id, created_at,"
            " decided_at, reported_at, reported_in) VALUES"
            " (?, 's1', ?, 'c1', 'rowan@example.com', ?, ?, ?, ?, ?, ?, ?, 1.0, ?, ?, ?)",
            [
                ("a-1", "call-1", "email.send", json.dumps(EMAIL), json.dumps(PROPOSED),
                 "Email to priya@acme.com: Contract", "sent", None, "m-1", 2.0, 3.0, 7),
                ("a-2", "call-2", "calendar.change", "{}", None, "Invite priya@acme.com", "unknown",
                 "Atlas can't tell whether it was done: check before trying again.", None, 2.5,
                 None, None),
            ],
        )  # fmt: skip
        database.commit()

        migrate(database)
        kept = cards_of_session(database, "s1")
        slack = create_card(
            database,
            session_id="s1",
            tool_call_id="call-3",
            connection_id="c2",
            account="rowan@example.com",
            kind="slack.send",
            payload={"text": "Thursday works."},
            summary="Slack message to #deals in Esoteria",
            now=4.0,
        )
        start_sending(database, slack.id, slack.payload, now=5.0)
        posted = finish(
            database,
            slack.id,
            "sent",
            result_id="1791558000.000300",
            result_link="https://esoteria.slack.com/archives/C0DEALS/p1791558000000300",
        )

    assert [(c.id, c.kind, c.status, c.result_id, c.edited) for c in kept] == [
        ("a-1", "email.send", "sent", "m-1", True),
        ("a-2", "calendar.change", "unknown", None, False),
    ]
    assert kept[0].payload == EMAIL
    assert kept[1].problem == "Atlas can't tell whether it was done: check before trying again."
    assert [c.result_link for c in kept] == [None, None]
    assert posted is not None
    assert (posted.kind, posted.status, posted.result_link) == (
        "slack.send",
        "sent",
        "https://esoteria.slack.com/archives/C0DEALS/p1791558000000300",
    )


CRM_CHANGES = "202610111200_approvals_take_crm_changes.sql"
NOTE = {"title": "Acme", "text": "Pilot signed."}


def test_mac_cards_made_before_crm_changes_are_kept_and_every_kind_fits(tmp_path: Path) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < CRM_CHANGES:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        # Written as that schema's code wrote it: today's reads name columns added later.
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, summary, created_at) VALUES ('note-1', 's1', 'call-1', 'device-1',"
            " 'Rowan''s MacBook', 'notes.append', ?, 'Add to the note Acme', 1.0)",
            (json.dumps(NOTE),),
        )

        migrate(database)
        kinds = get_args(CardKind.__value__)
        made = [
            create_card(
                database,
                session_id="s1",
                tool_call_id=f"call-{kind}",
                connection_id="c1",
                account="rowan@example.com",
                kind=kind,
                payload={},
                summary=kind,
                now=2.0,
            )
            for kind in kinds
        ]
        kept = cards_of_session(database, "s1")

    assert (kept[0].id, kept[0].kind, kept[0].payload) == ("note-1", "notes.append", NOTE)
    assert [card.kind for card in made] == list(kinds)
    assert {"crm.change", "notes.append", "imessage.send"} <= set(kinds)


FINANCE_CARDS = "202610121300_approvals_take_finance_cards.sql"
SPENT = {"said": "Looked up 25 people: found 19 emails, 19 credits spent."}


def test_a_spends_outcome_is_kept_when_the_table_takes_finance_cards(tmp_path: Path) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < FINANCE_CARDS:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, summary, status, outcome, created_at) VALUES ('spend-1', 's1', 'call-1',"
            " 'c1', 'rowan@example.com', 'credits.spend', '{}', 'Get emails', 'sent', ?, 1.0)",
            (json.dumps(SPENT),),
        )

        migrate(database)
        [kept] = cards_of_session(database, "s1")

    assert (kept.id, kept.kind, kept.status, kept.outcome) == (
        "spend-1",
        "credits.spend",
        "sent",
        SPENT,
    )


CAMPAIGN_CARDS = "202610112352_approvals_take_campaign_cards.sql"
APP_LAUNCHES = "202610120200_approvals_take_app_launches.sql"
# Every column the approvals table had once it took the campaign cards, in its order.
_COLUMNS = (
    "id, session_id, tool_call_id, connection_id, account, kind, payload, proposed_payload,"
    " summary, status, problem, result_id, result_link, created_at, decided_at, reported_at,"
    " reported_in, picture, outcome"
)
# The columns before the campaign cards' rebuild added `outcome`.
_BEFORE_OUTCOME = _COLUMNS.removesuffix(", outcome")


def _migrated_before(tmp_path: Path, name: str) -> Path:
    """A folder of every migration named before `name`."""
    before = tmp_path / name
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < name:
            shutil.copy(migration, before)
    return before


def _cards_then(database: sqlite3.Connection, *, campaign_cards: bool) -> None:
    """A card of each kind the table took then, with every column filled as that schema could
    hold it (a spend's outcome once it took the campaign cards), and the requested action and
    (once there are researches) the research that name cards."""
    database.execute(
        "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
        " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
    )
    kinds = ["email.send", "slack.send", "browser.send", "crm.change", "imessage.send"]
    kinds += ["credits.spend", "instantly.send"] if campaign_cards else []
    columns = _COLUMNS if campaign_cards else _BEFORE_OUTCOME
    for at, kind in enumerate(kinds):
        row: list[Any] = [
            f"card-{at}", "s1", f"call-{at}", f"c{at}", "rowan@example.com", kind,
            json.dumps(EMAIL), json.dumps(PROPOSED), f"Card {at}", "sent", None, f"r-{at}",
            f"https://example.com/{at}", float(at), at + 0.5, at + 0.7, at, "JPEG",
        ]  # fmt: skip
        if campaign_cards:
            row.append(json.dumps({"said": f"Done {at}."}))
        database.execute(
            f"INSERT INTO approvals ({columns}) VALUES ({', '.join('?' * len(row))})", row
        )
    database.execute(
        "INSERT INTO tasks (id, session_id, message_id, instruction, trigger, toolset, status,"
        " created_at, updated_at) VALUES ('task-1', 's1', 1, 'Email Priya', 'chat', 'chat',"
        " 'completed', 1.0, 1.0)"
    )
    database.execute("INSERT INTO requested_actions VALUES ('card-0', 'task-1')")
    if campaign_cards:
        database.execute(
            "INSERT INTO researches (approval_id, list_id, question, function_id, started_at)"
            " VALUES ('card-5', 'list-1', 'Who sells there?', 'fn-1', 2.0)"
        )
    database.commit()


def _every_card(database: sqlite3.Connection, columns: str) -> list[tuple[Any, ...]]:
    return database.execute(f"SELECT rowid, {columns} FROM approvals ORDER BY rowid").fetchall()


@pytest.mark.no_database
@pytest.mark.parametrize("arrives_after", [CAMPAIGN_CARDS, APP_LAUNCHES])
def test_every_card_is_kept_whole_when_the_table_takes_app_launches(
    tmp_path: Path, arrives_after: str
) -> None:
    """The app launches' rebuild arrives on a profile that took the campaign cards' rebuild
    already, or in the same catch-up as it."""
    already = arrives_after == APP_LAUNCHES
    with closing(open_database()) as database:
        migrate(database, _migrated_before(tmp_path, arrives_after))
        _cards_then(database, campaign_cards=already)
        columns = _COLUMNS if already else _BEFORE_OUTCOME
        expected = _every_card(database, columns)

        assert APP_LAUNCHES in migrate(database)
        kept = _every_card(database, columns)
        dangling = database.execute("PRAGMA foreign_key_check").fetchall()
        requested = database.execute("SELECT action_id FROM requested_actions").fetchall()
        researched = database.execute("SELECT approval_id FROM researches").fetchall()
        launch = create_card(
            database,
            session_id="s1",
            tool_call_id="call-launch",
            connection_id="c-hunter",
            account="rowan@example.com",
            kind="app.launch",
            payload={"app": "Hunter", "action": "Start-Sequence"},
            summary="Start-Sequence in Hunter",
            now=9.0,
        )

    assert kept == expected
    assert dangling == []
    assert requested == [("card-0",)]
    assert researched == ([("card-5",)] if already else [])
    assert launch.kind == "app.launch"


@pytest.mark.no_database
def test_a_failed_app_launches_rebuild_leaves_every_card_as_it_was(tmp_path: Path) -> None:
    failing = tmp_path / "failing"
    shutil.copytree(MIGRATIONS, failing)
    rebuild = failing / APP_LAUNCHES
    rebuild.write_text(rebuild.read_text() + "SELECT abs(-9223372036854775808);\n")
    with closing(open_database()) as database:
        migrate(database, _migrated_before(tmp_path, APP_LAUNCHES))
        _cards_then(database, campaign_cards=True)
        expected = _every_card(database, _COLUMNS)

        with pytest.raises(sqlite3.OperationalError, match="integer overflow"):
            migrate(database, failing)
        applied = {name for (name,) in database.execute("SELECT name FROM applied_migrations")}
        kept = _every_card(database, _COLUMNS)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            create_card(
                database,
                session_id="s1",
                tool_call_id="call-launch",
                connection_id="c-hunter",
                account="rowan@example.com",
                kind="app.launch",
                payload={},
                summary="Start-Sequence in Hunter",
                now=9.0,
            )

    assert kept == expected
    assert APP_LAUNCHES not in applied


SALES_QUOTES = "202610152000_approvals_take_sales_quotes.sql"
# Every column the approvals table had before it took Sales quotes, in its order.
_BEFORE_QUOTES = _COLUMNS + ", decided_by, revised_from, heading"


@pytest.mark.no_database
def test_every_card_is_kept_whole_when_the_table_takes_sales_quotes(tmp_path: Path) -> None:
    with closing(open_database()) as database:
        migrate(database, _migrated_before(tmp_path, SALES_QUOTES))
        _cards_then(database, campaign_cards=True)
        database.execute(
            "UPDATE approvals SET decided_by = 'pressed', revised_from = ?, heading = 'Reply'",
            (json.dumps(PROPOSED),),
        )
        database.commit()
        expected = _every_card(database, _BEFORE_QUOTES)

        assert SALES_QUOTES in migrate(database)
        kept = _every_card(database, _BEFORE_QUOTES)
        dangling = database.execute("PRAGMA foreign_key_check").fetchall()
        named = database.execute(
            "SELECT (SELECT action_id FROM requested_actions), (SELECT approval_id FROM researches)"
        ).fetchone()
        quote = create_card(
            database,
            session_id="s1",
            tool_call_id="call-quote",
            connection_id=None,
            account="Atlas",
            kind="sales.quote",
            payload={"who": "The 25 people you listed", "lines": []},
            summary="Find work emails, up to 25",
            now=9.0,
        )

    assert kept == expected
    assert dangling == []
    assert named == ("card-0", "card-5")
    assert (quote.kind, quote.connection_id) == ("sales.quote", None)


def test_a_card_made_before_its_tool_was_renamed_reads_as_the_tool_now(
    database: sqlite3.Connection,
) -> None:
    database.execute(
        "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
        " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
    )
    request = {"method": "drive.files.create", "summary": "Make the Acme plan doc"}
    made = create_card(
        database,
        session_id="s1",
        tool_call_id="call-1",
        connection_id=None,
        account="maya@northwind.io",
        kind="tool.action",
        payload={"tool": "google_api_call", "arguments": request},
        summary="Make the Acme plan doc",
        now=1.0,
    )

    assert made.payload == {"tool": "RunGoogleMethod", "arguments": request}
