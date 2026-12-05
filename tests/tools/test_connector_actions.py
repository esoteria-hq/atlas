"""Every tool that works through one of the user's connections declares its row on its account's
page, or that it is no action of its own, and what its row says it does agrees with what the code
checks: a row that only reads is for a tool that changes nothing."""

import pytest

from atlas.connector_action_words import Row
from atlas.tools.registry import (
    Account,
    Drafts,
    register,
    registered_names,
    row_of,
    tools_where,
)
from atlas.tools.tool_effects import Effects, changes_something


def _nothing(_args: dict[str, object], _context: object) -> str:
    return "{}"


def test_a_tool_through_an_account_that_declares_no_row_fails_as_it_registers() -> None:
    with pytest.raises(ValueError, match="declares no row="):
        register(
            "ReadTestDeals",
            {"description": "Read deals.", "parameters": {"type": "object"}},
            _nothing,
            needs=Account("crm"),
            namespace="apps",
            step=("check", "open deals"),
        )

    assert "ReadTestDeals" not in registered_names()


def test_a_row_is_only_for_a_tool_through_an_account() -> None:
    with pytest.raises(ValueError, match="works through no account"):
        register(
            "ReadTestNotes",
            {"description": "Read notes.", "parameters": {"type": "object"}},
            _nothing,
            namespace="atlas",
            step=("read", "your notes"),
            row=("Read notes", "reads"),
        )

    assert "ReadTestNotes" not in registered_names()


def test_a_row_that_only_reads_is_for_a_tool_that_changes_nothing() -> None:
    for name in registered_names():
        words = row_of(name)
        if words is not None and changes_something(name):
            assert words[1] != "reads", name


def test_a_tool_always_asks_only_when_it_makes_a_card_on_a_row_that_acts() -> None:
    cases: list[tuple[Row, Effects]] = [
        (("Read deals", "reads"), Effects(makes_card=True, always_asks=True)),
        (("Buy deals", "spends"), Effects(always_asks=True)),
    ]
    for row, effects in cases:
        with pytest.raises(ValueError, match="always asks but makes no card on a row that acts"):
            register(
                "BuyTestDeals",
                {"description": "Buy deals.", "parameters": {"type": "object"}},
                _nothing,
                needs=Account("crm"),
                namespace="apps",
                step=("update", "open deals"),
                row=row,
                effects=effects,
            )

    assert "BuyTestDeals" not in registered_names()


def test_a_send_that_makes_its_own_card_and_declares_no_drafts_fails_as_it_registers() -> None:
    with pytest.raises(ValueError, match=r"declare drafts=Drafts\(card=, called=\)"):
        register(
            "SendTestNote",
            {"description": "Send a note.", "parameters": {"type": "object"}},
            _nothing,
            needs=Account("crm"),
            namespace="apps",
            step=("send", "a note"),
            row=("Send notes", "sends"),
            effects=Effects(makes_card=True),
        )

    assert "SendTestNote" not in registered_names()


def test_only_the_send_rows_of_email_and_slack_make_drafts() -> None:
    assert tools_where(lambda tool: tool.drafts is not None) == {"SendEmail", "SendSlackMessage"}
    with pytest.raises(ValueError, match="its row is no send"):
        register(
            "ChangeTestDeals",
            {"description": "Change deals.", "parameters": {"type": "object"}},
            _nothing,
            needs=Account("crm"),
            namespace="apps",
            step=("update", "open deals"),
            row=("Update deals", "changes"),
            drafts=Drafts(card="crm.change", called="deal changes"),
        )
