"""The store reads a quote's lookups as the Quote card counts them: the same steps look things up,
and the same ones count what a search found."""

import sqlite3

import pytest

from atlas.approvals.sales_quotes import STEPS
from atlas.store import sales_quotes, stackless_campaigns
from atlas.store.approvals import Card


def test_the_store_counts_each_step_as_the_quote_card_does() -> None:
    assert {step for step, each in STEPS.items() if each.searches} == sales_quotes.SEARCHES
    assert {
        step for step, each in STEPS.items() if each.unit and not each.checked
    } == sales_quotes.LOOKUPS


RECIPIENT_STEPS = ["people", "work_emails", "phones", "research_and_writing"]


@pytest.mark.parametrize("largest", RECIPIENT_STEPS)
def test_a_quote_reaches_as_many_people_as_its_largest_step_that_finds_whom_to_write(
    largest: str,
) -> None:
    lines = [
        ("companies", 500),
        ("jobs", 800),
        ("enrichment", 900),
        *[(step, 70 if step == largest else 10 + i) for i, step in enumerate(RECIPIENT_STEPS)],
    ]
    quote = Card(
        id="quote-1",
        session_id="s",
        tool_call_id="call-1",
        connection_id=None,
        account="",
        kind="sales.quote",
        payload={
            "who": "Acme's heads of sales",
            "lines": [{"step": step, "most": most} for step, most in lines],
            "sending": {
                "emails": 3,
                "over_days": 10,
                "mailbox": "maya@acme.com",
                "connection_id": "gmail-1",
            },
        },
        proposed_payload=None,
        summary="Quote",
        status="sent",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=0.0,
        decided_at=0.0,
    )

    funded = stackless_campaigns.sends(sqlite3.connect(":memory:"), quote)

    assert funded is not None and funded.people == 70
