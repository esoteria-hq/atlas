"""Shown money findings shaped like a busy user's (ESO-185's jordanatlas had 379): each a card of a
routine's run or of Atlas's own work, its benefit's assessment about 5 KB of the model's words
(said of "the user", money in cents and in currency, six cited passages, four of them research
steps that opened a Rolodex page), a third with money already in the ledger, and as many old
benefits no card shows any more. Written straight to the tables `financial.submit` writes, in one
transaction, so 400 seed in seconds."""

import json
import sqlite3
import uuid

from atlas.store.db import transaction
from atlas.store.financial_models import Assessment
from tests.api.heavy_profile import DAY, prose, result_card

COMPANIES = ("Acme", "Globex", "Initech", "Umbrella", "Hooli", "Northwind")


def assessment(number: int, *, goal: str = "") -> Assessment:
    """The `number`th finding: a renewal worth $5,000 to $44,000, its goal `goal` if given."""
    company = COMPANIES[number % len(COMPANIES)]
    dollars = (number % 40 + 5) * 1_000
    calls = [f"call-{number}-{k}" for k in range(4)]
    return Assessment.model_validate(
        {
            "category": "save" if number % 3 == 0 else "grow",
            "reason": f"The user's renewal with {company} is worth {dollars * 100:,} cents "
            f"({dollars:,} USD). " + prose(500, number),
            "goal": goal or f"Renew the user's {company} deal at {dollars:,} USD",
            "success_condition": f"{company} signs the renewal order form. " + prose(150, number),
            "evidence": [
                {"source": "card", "quote": f"{company} renewal at {dollars:,} USD. " + prose(150)},
                {"source": "context", "quote": prose(250, number + 1)},
                *[
                    {
                        "source": call,
                        "quote": f"The {company} deal is worth {dollars:,} USD a "
                        "year. " + prose(200, number + k),
                    }
                    for k, call in enumerate(calls)
                ],
            ],
            "identity": {"resource": f"{company} renewal {number}", "scope": "annual renewal"},
            "amount": {"unit_amount": str(dollars), "currency": "USD", "direct_cost": "50"},
            "assumptions": [
                f"The user's price holds at {dollars:,} USD. " + prose(120, number + k)
                for k in range(4)
            ],
            "uncertainty": "The user's champion may move teams. " + prose(450, number + 4),
            "relevance": {
                "evidence": [{"source": calls[0], "quote": prose(150, number + 5)}],
                "reason": "The user asked to keep renewals moving. " + prose(200, number + 6),
            },
        }
    )


def money_findings(
    database: sqlite3.Connection, *, now: float, count: int, runs: list[str], first: int = 0
) -> list[str]:
    """`count` shown findings numbered from `first`, two in three on the card of the next of
    `runs` (routine runs' task ids, one each) and the rest on cards of Atlas's own work, and
    `count` old benefits no card shows; the shown benefits' ids, in order."""
    shown: list[str] = []
    next_run = iter(runs)
    with transaction(database):
        for number in range(first, first + count):
            at = now - (number - first) * 600
            if number % 3 != 2:
                task_id = next(next_run)
                database.execute(
                    "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,origin_id,"
                    "visible,communication,shown_at,your_move) VALUES(?,?,?,'routine',?,1,?,?,?)",
                    (
                        task_id,
                        f"Renewal {number}",
                        at,
                        uuid.uuid4().hex,
                        prose(500, number),
                        at,
                        prose(120, number),
                    ),
                )
            else:
                task_id = result_card(database, 1_000 + number, now=now, questions=0, steps=1).id
            shown.append(_assessed(database, f"execution:{task_id}", number, at))
        for number in range(first, first + count):
            database.execute(
                "INSERT INTO financial_outcomes(id,identity,assessment,book,updated_at) "
                "VALUES(?,?,?,?,?)",
                (
                    f"gone-{number}",
                    f"gone-identity-{number}",
                    assessment(number).model_dump_json(),
                    "grow",
                    now - 40 * DAY,
                ),
            )
    return shown


def _assessed(database: sqlite3.Connection, card_key: str, number: int, at: float) -> str:
    """The card's research done: its benefit, the four Rolodex pages its steps read, and for a
    third of them the money secured this month."""
    found = assessment(number)
    amount = found.amount
    assert amount is not None
    encoded, session, outcome = found.model_dump_json(), uuid.uuid4().hex, f"outcome-{number}"
    database.execute(
        "INSERT INTO financial_outcomes(id,identity,assessment,amount_cents,aggregate_cents,"
        "currency,book,updated_at,source_session) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            outcome,
            f"identity-{number}",
            encoded,
            amount.cents(),
            amount.aggregate(),
            "USD",
            found.category,
            at,
            session,
        ),
    )
    for k in range(4):
        company = COMPANIES[(number + k) % len(COMPANIES)].lower()
        database.execute(
            "INSERT INTO financial_evidence(session_id,call_id,content,observed_at,refs) "
            "VALUES(?,?,?,?,?)",
            (
                session,
                f"call-{number}-{k}",
                json.dumps({"path": f"companies/{company}.md", "text": prose(1_500, number + k)}),
                at,
                json.dumps([{"tool": "ReadRolodexFile"}]),
            ),
        )
    database.execute(
        "UPDATE financial_cards SET state='assessed',assessment=?,assessed_revision=revision,"
        "outcome_id=?,session_id=?,updated_at=? WHERE card_key=?",
        (encoded, outcome, session, at, card_key),
    )
    if number % 3 == 0:
        database.execute(
            "INSERT INTO financial_ledger(outcome_id,event_id,amount_cents,effective_at,"
            "observed_at,stage,book,currency,evidence,allocation,finding) "
            "VALUES(?,?,?,?,?,'secured',?,'USD',?,'renewal','{}')",
            (
                outcome,
                f"event-{number}",
                amount.cents() // 2,
                at,
                at,
                found.category,
                json.dumps([{"source": "card", "quote": "Signed."}]),
            ),
        )
    return outcome
