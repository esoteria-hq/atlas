"""scripts/card_outcome_examples.py: every card outcome example the desktop's fake engine is
checked against is the outcome the engine decides now, over every kind and every state."""

import json
from typing import get_args

from card_outcome_examples import EXAMPLES, outcome_of, render

from atlas.api.contracts.card_outcome import CardOutcomeState
from atlas.card_kinds import CardKind


def test_every_example_is_the_outcome_the_engine_decides() -> None:
    assert EXAMPLES.read_text() == render(), (
        "stale: run `uv run python scripts/card_outcome_examples.py`"
    )


def test_the_examples_cover_every_kind_and_every_state() -> None:
    cards = [example["card"] for example in json.loads(EXAMPLES.read_text())]
    assert {card["kind"] for card in cards} == set(get_args(CardKind.__value__))
    assert {card["outcome"]["state"] for card in cards} == set(get_args(CardOutcomeState.__value__))


def test_a_settled_line_says_its_yes_once() -> None:
    # Live 2026-11-06 a declined invite's line read "Declined Decline Contoso quarterly review".
    declined = {
        "decided_by": "pressed",
        "kind": "calendar.change",
        "status": "sent",
        "summary": "Decline Contoso quarterly review, Mon Nov 9, from elena@contoso.com",
        "yes_word": "Decline",
    }
    cancelled = {**declined, "summary": "Cancel Key test, Wed Oct 14", "yes_word": "Cancel meeting"}
    kept = {"drafts": None, "ending": None}

    line = outcome_of(declined, kept)
    assert (line["word"], line["detail"]) == (
        "Declined",
        "Contoso quarterly review, Mon Nov 9, from elena@contoso.com",
    )
    assert outcome_of(cancelled, kept)["detail"] == "Key test, Wed Oct 14"
    rule = {
        **declined,
        "kind": "rule.change",
        "summary": 'Add rule to Ask first: "Emails to Acme"',
        "yes_word": "Add rule",
    }
    assert outcome_of(rule, kept)["detail"] == 'Ask first: "Emails to Acme"'
