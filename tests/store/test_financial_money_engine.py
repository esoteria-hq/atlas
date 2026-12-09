"""Money engine regressions: shorthand numbers, zero-amount rejection, realization schema/proof."""

import uuid
from contextlib import closing
from datetime import UTC
from decimal import Decimal

import pytest

from atlas.source_refs import SourceRef
from atlas.store import approvals, financial, month_worth, sessions
from atlas.store.db import connect
from atlas.store.financial_models import AmountInputs, Assessment
from atlas.store.financial_numbers import numbers_in
from atlas.store.month_worth import month_of

NOW = 1791532800.0


def test_numbers_in_parses_k_million_and_billion_shorthand_without_false_positives() -> None:
    parsed = numbers_in(
        [
            "Budget is $3k, renewal 40K, expansion $1.5M, contract 2.5m USD, fund $2bn.",
            "Run 5km in 5m carrying 10kg; quote is 2 thousand and 3 million.",
        ]
    )
    assert Decimal("3000") in parsed
    assert Decimal("40000") in parsed
    assert Decimal("1500000") in parsed
    assert Decimal("2500000") in parsed
    assert Decimal("2000000000") in parsed
    assert Decimal("2000") in parsed
    assert Decimal("3000000") in parsed
    # Non-monetary units must not scale to thousands/millions.
    assert Decimal("5000") not in parsed
    assert Decimal("5000000") not in parsed
    assert Decimal("10000") not in parsed


def test_zero_net_amount_is_rejected_on_submit_while_old_stored_rows_still_read() -> None:
    # Existing persisted JSON with net 0 must still deserialize without crashing reads.
    zero_amount = AmountInputs(unit_amount=Decimal(100), baseline=Decimal(100), currency="USD")
    assert zero_amount.cents() == 0

    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={
                "to": ["client@example.test"],
                "subject": "Order Zero",
                "body": "Order Zero costs 100 USD and pays 100 USD.",
            },
            summary="Follow up Order Zero",
            now=NOW,
        )
        key = f"approval:{card.id}"
        req = financial.request(database, key)
        assert req is not None
        research_session = uuid.uuid4().hex
        assert financial.start(database, key, req["revision"], research_session, NOW)
        assessment = Assessment.model_validate(
            {
                "category": "grow",
                "reason": "Order Zero breaks even.",
                "goal": "Deliver Order Zero",
                "success_condition": "Accepted delivery.",
                "identity": {"resource": "Order Zero", "scope": "fee"},
                "evidence": [
                    {"source": "card", "quote": "Order Zero costs 100 USD and pays 100 USD."}
                ],
                "amount": {"unit_amount": "100", "baseline": "100", "currency": "USD"},
            }
        )
        with pytest.raises(ValueError, match="positive"):
            financial.submit(database, research_session, assessment, NOW)


def test_realizations_schema_describes_realization_stages_and_fields() -> None:
    schema = Assessment.model_json_schema()
    realizations = schema["properties"]["realizations"]["description"]
    assert "secured" in realizations
    assert "earned" in realizations
    assert "received" in realizations
    fields = schema["$defs"]["Realization"]["properties"]
    assert "cents" in fields["amount_cents"]["description"].lower()
    assert "unix" in fields["effective_at"]["description"].lower()
    assert "external" in fields["evidence"]["description"].lower()


def test_shorthand_and_case_insensitive_resource_succeed_for_realization() -> None:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={
                "to": ["client@example.test"],
                "subject": "Order Seven",
                "body": "Order Seven proposal is $3k.",
            },
            summary="Follow up Order Seven",
            now=NOW,
        )
        key = f"approval:{card.id}"
        req = financial.request(database, key)
        assert req is not None
        research_session = uuid.uuid4().hex
        assert financial.start(database, key, req["revision"], research_session, NOW)
        financial.remember(
            database,
            research_session,
            "slack-proof",
            "ORDER SEVEN signed and paid $3k today.",
            NOW,
            (SourceRef(tool="ReadSlackConversation", resource="C123:1700.1"),),
        )
        assessment = Assessment.model_validate(
            {
                "category": "grow",
                "reason": "Order Seven adds revenue.",
                "goal": "Close Order Seven",
                "success_condition": "Client signs and pays.",
                "identity": {"resource": "Order Seven", "scope": "proposal"},
                "evidence": [{"source": "card", "quote": "Order Seven proposal is $3k."}],
                "amount": {"unit_amount": "3000", "currency": "USD"},
                "realizations": [
                    {
                        "event_id": "signed-1",
                        "allocation": "full-deal",
                        "amount_cents": 300000,
                        "effective_at": NOW,
                        "stage": "received",
                        "evidence": [
                            {
                                "source": "slack-proof",
                                "quote": "ORDER SEVEN signed and paid $3k today.",
                            }
                        ],
                    }
                ],
            }
        )
        financial.submit(database, research_session, assessment, NOW)
        summary = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert summary["in_play"] == []
        assert summary["realized"] == [{"book": "grow", "currency": "USD", "amount_cents": 300000}]


def test_zero_cent_outcome_counts_as_answer_in_month_worth() -> None:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={"to": ["a@b.test"], "subject": "Hi", "body": "Hello"},
            summary="Say hi",
            now=NOW,
        )
        database.execute(
            "UPDATE approvals SET status='sent', decided_at=? WHERE id=?", (NOW, card.id)
        )
        database.execute(
            "INSERT INTO financial_outcomes(id,identity,assessment,amount_cents,aggregate_cents,"
            "currency,book,updated_at) VALUES('o-zero','id','{}',0,0,'USD','grow',?)",
            (NOW,),
        )
        database.execute(
            "UPDATE financial_cards SET state='assessed',outcome_id='o-zero' WHERE card_key=?",
            (f"approval:{card.id}",),
        )
        assert month_worth.answers(database, month_of("2026-10", now=NOW, zone=UTC)) == 1


def test_financial_context_reports_current_approval_status_for_sent_cards() -> None:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={"to": ["priya@acme.test"], "subject": "Pilot", "body": "Proposal for $3k"},
            summary="Send pilot proposal",
            now=NOW,
        )
        key = f"approval:{card.id}"
        assert financial.context(database, key)["approval_status"] == "pending"
        approvals.start_sending(database, card.id, card.payload, now=NOW + 10)
        approvals.finish(database, card.id, "sent")
        ctx = financial.context(database, key)
        assert ctx["approval_status"] == "sent"
        assert ctx["approval_decided_at"] == NOW + 10


def test_financial_views_expose_amount_basis_for_estimated_and_observed_figures() -> None:
    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id=session,
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={
                "to": ["larch@example.test"],
                "subject": "Referral",
                "body": "Larch referral terms pay roughly 125 USD per referral.",
            },
            summary="Follow up Larch referral",
            now=NOW,
        )
        key = f"approval:{card.id}"
        research_session = uuid.uuid4().hex
        assert financial.start(database, key, 1, research_session, NOW)
        financial.remember(
            database,
            research_session,
            "terms",
            "Comparable accepted referrals pay 125 USD.",
            NOW,
        )
        assessment = Assessment.model_validate(
            {
                "category": "grow",
                "reason": "Comparable referral fee.",
                "goal": "Have one referral accepted",
                "success_condition": "Referral accepted.",
                "evidence": [
                    {"source": "terms", "quote": "Comparable accepted referrals pay 125 USD."}
                ],
                "identity": {"source": "terms", "resource": "125 USD", "scope": "referral"},
                "amount": {
                    "unit_amount": "125",
                    "quantity": "1",
                    "baseline": "0",
                    "direct_cost": "0",
                    "currency": "USD",
                    "basis": "estimated",
                },
                "assumptions": ["Published referral terms apply to this invitation."],
            }
        )
        financial.submit(database, research_session, assessment, NOW)
        view = financial.views(database, [key])[key]
        assert view["amount_cents"] == 12500
        assert view["basis"] == "estimated"
