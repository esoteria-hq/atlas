"""A send its lost connection turned back waits again, its yes spent and its Send's rule dropped; a
payment keeps failing; a user's yes on a held card is refused, Atlas's own send under a rule is
not (it is turned back instead)."""

import sqlite3
from contextlib import closing

import pytest

from atlas.approvals.approval_authority import CardRefused, check_approval
from atlas.card_kinds import CardKind
from atlas.store import (
    approvals,
    connect_cards,
    connections,
    custom_mcp,
    db,
    draft_rule_choices,
    returned_cards,
    sessions,
)
from tests.api.test_row_titles import draft


def lost_slack(database: sqlite3.Connection) -> connections.Connection:
    account = connections.save_connection(
        database, provider="slack", address="user@example.com", name="Northwind", scopes=(), now=1
    )
    connections.mark_needs_reconnect(database, account, "Sign in again.")
    return account


def lost_custom(
    database: sqlite3.Connection, name: str = "Company CRM", url: str = "https://crm.example/mcp"
) -> connections.Connection:
    """A custom connection the user named `name` on Connectors, which stopped letting Atlas in."""
    saved = custom_mcp.save(database, name=name, url=url, auth="oauth", tools=[], now=1)
    account = connections.find_connection(database, saved.id)
    assert account is not None
    connections.mark_needs_reconnect(database, account, "Sign in again.")
    return account


def sending(
    database: sqlite3.Connection,
    account: connections.Connection,
    kind: CardKind = "slack.send",
    summary: str = "Slack to #deals: Acme pilot update",
    source: sessions.Source = "job",
) -> approvals.Card:
    card = draft(database, summary, kind=kind, source=source)
    database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (account.id, card.id))
    started = approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")
    assert started is not None
    return started


def test_a_draft_its_lost_connection_turned_back_waits_with_its_rule_dropped() -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        card = sending(database, account)
        draft_rule_choices.choose(database, card.id, "Don't ask before posting in #deals", now=2)

        back = returned_cards.turn_back(database, card, now=3)

        assert back is not None
        assert (back.status, back.decided_at, back.decided_by) == ("pending", None, None)
        assert returned_cards.marks(database, [card.id]) == {card.id: (3.0, account.id)}
        assert draft_rule_choices.outcome(database, card.id) == "not_sent"


def test_a_payment_or_a_card_whose_connection_is_well_is_not_turned_back() -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        payment = sending(database, account, kind="finance.buy")
        well = connections.save_connection(
            database, provider="slack", address="two@example.com", name="Two", scopes=(), now=1
        )
        fine = sending(database, well, summary="Slack to #deals: Globex renewal note")

        assert returned_cards.turn_back(database, payment, now=3) is None
        assert returned_cards.turn_back(database, fine, now=3) is None
        assert returned_cards.marks(database, [payment.id, fine.id]) == {}


def test_a_chats_card_turned_back_puts_up_a_connect_card_under_its_call() -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        card = sending(database, account, source="chat")

        assert returned_cards.turn_back(database, card, now=3) is not None

        [asked] = connect_cards.of_session(database, card.session_id)
        assert (asked.tool_call_id, asked.connector, asked.state) == (
            card.tool_call_id,
            "slack",
            "waiting",
        )
        assert (asked.task_id, asked.target_account, asked.target_workspace) == (None, "", "")


def test_a_second_card_turned_back_in_that_chat_adds_no_second_connect_card() -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        first = sending(database, account, source="chat")
        other = approvals.create_card(
            database,
            session_id=first.session_id,
            tool_call_id="draft-2",
            connection_id=account.id,
            account="user@example.com",
            kind="slack.send",
            payload=first.payload,
            summary="Slack to #deals: Globex renewal note",
            now=1,
        )
        second = approvals.start_sending(database, other.id, other.payload, now=2, by="pressed")
        assert second is not None

        returned_cards.turn_back(database, first, now=3)
        returned_cards.turn_back(database, second, now=4)

        asked = connect_cards.of_session(database, first.session_id)
        assert [card.tool_call_id for card in asked] == [first.tool_call_id]


def test_a_card_off_chats_turned_back_puts_up_no_connect_card() -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        card = sending(database, account)

        assert returned_cards.turn_back(database, card, now=3) is not None

        assert connect_cards.of_session(database, card.session_id) == []


@pytest.mark.parametrize("by", ["pressed", "spoken", "typed"])
def test_the_users_yes_on_a_held_card_is_refused(by: approvals.DecidedBy) -> None:
    with closing(db.connect()) as database:
        account = lost_slack(database)
        card = draft(database, "Slack to #deals: Acme pilot update")
        database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (account.id, card.id))
        held = approvals.find_card(database, card.id)
        assert held is not None

        with pytest.raises(CardRefused, match=r"^Reconnect Slack first\.$"):
            check_approval(database, held, held.payload, now=2, by=by)
        check_approval(database, held, held.payload, now=2, by=None)


def test_a_chats_cards_turned_back_by_two_lost_custom_connections_each_ask_for_their_own() -> None:
    with closing(db.connect()) as database:
        crm = lost_custom(database)
        erp = lost_custom(database, "Acme ERP", "https://erp.example/mcp")
        first = sending(database, crm, kind="tool.action", source="chat")
        other = approvals.create_card(
            database,
            session_id=first.session_id,
            tool_call_id="action-2",
            connection_id=erp.id,
            account="",
            kind="tool.action",
            payload=first.payload,
            summary="Update the Globex account",
            now=1,
        )
        second = approvals.start_sending(database, other.id, other.payload, now=2, by="pressed")
        assert second is not None

        returned_cards.turn_back(database, first, now=3)
        returned_cards.turn_back(database, second, now=4)

        asked = connect_cards.of_session(database, first.session_id)
        assert [(card.name, card.server_url) for card in asked] == [
            ("Company CRM", "https://crm.example/mcp"),
            ("Acme ERP", "https://erp.example/mcp"),
        ]


def test_the_users_yes_on_a_card_a_lost_custom_connection_holds_names_it() -> None:
    with closing(db.connect()) as database:
        account = lost_custom(database)
        card = draft(database, "Update the Acme account", kind="tool.action")
        database.execute("UPDATE approvals SET connection_id=? WHERE id=?", (account.id, card.id))
        held = approvals.find_card(database, card.id)
        assert held is not None

        with pytest.raises(CardRefused, match=r"^Reconnect Company CRM first\.$"):
            check_approval(database, held, held.payload, now=2, by="pressed")


def test_a_chats_connect_card_for_a_lost_custom_connection_settles_once_it_is_reconnected() -> None:
    with closing(db.connect()) as database:
        crm = lost_custom(database)
        card = sending(database, crm, source="chat")
        returned_cards.turn_back(database, card, now=5)
        [asked] = connect_cards.of_session(database, card.session_id)

        reconnect(database, crm, now=10)

        assert [card.id for card in connect_cards.answered(database)] == [asked.id]
        reconnected = connections.find_connection(database, crm.id)
        assert reconnected is not None
        assert reconnected.connected_at == 10


def test_a_returned_cards_connect_card_waits_for_its_own_connection_of_two_at_one_address() -> None:
    with closing(db.connect()) as database:
        crm = lost_custom(database, "Company CRM", "https://tools.example/mcp")
        sales = lost_custom(database, "Sales CRM", "https://tools.example/mcp")
        card = sending(database, sales, kind="tool.action", source="chat")
        returned_cards.turn_back(database, card, now=5)
        [asked] = connect_cards.of_session(database, card.session_id)
        assert (asked.name, asked.connection_id) == ("Sales CRM", sales.id)

        reconnect(database, crm, now=10)
        assert connect_cards.answered(database) == []
        reconnect(database, sales, now=11)
        assert [each.id for each in connect_cards.answered(database)] == [asked.id]


def reconnect(database: sqlite3.Connection, lost: connections.Connection, *, now: float) -> None:
    """The user's Reconnect on Connectors: the same custom connection saved again."""
    saved = custom_mcp.get(database, lost.id)
    custom_mcp.save(
        database,
        name=saved.name,
        url=saved.url,
        auth="oauth",
        tools=[],
        now=now,
        connection_id=lost.id,
        expected_generation=saved.generation,
    )
