"""Canonical financial money moves once across shared cards, portions and calendar months."""

import sqlite3
import uuid
from contextlib import closing
from datetime import UTC
from pathlib import Path
from typing import Any

import pytest

from atlas.source_refs import SourceRef
from atlas.store import approvals, financial, sessions, waits
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from atlas.store.month_worth import month_of
from tests.store.legacy_cards import create_legacy_card

NOW = 1791532800.0


def prepare(
    database: sqlite3.Connection,
    *,
    account: str = "user@example.test",
    order: str = "order-7",
    body: str = "",
    legacy: bool = False,
) -> str:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="test", now=NOW)
    create = create_legacy_card if legacy else approvals.create_card
    card = create(
        database,
        session_id=session,
        tool_call_id="prepare",
        connection_id=None,
        account=account,
        kind="email.send",
        payload={
            "to": ["client@example.test"],
            "subject": order,
            "body": body or f"{order} pays 800 USD; direct costs 50 USD.",
        },
        summary=f"Follow up {order}",
        now=NOW,
    )
    return f"approval:{card.id}"


def finding(*, order: str = "order-7", events: list[dict[str, Any]] | None = None) -> Assessment:
    return Assessment.model_validate(
        {
            "category": "grow",
            "reason": "An additional independently evidenced order.",
            "goal": "Deliver the order",
            "success_condition": "Accepted work earns the fee.",
            "identity": {"resource": order, "scope": "delivery fee"},
            "evidence": [
                {"source": "card", "quote": f"{order} pays 800 USD; direct costs 50 USD."}
            ],
            "amount": {"unit_amount": "800", "direct_cost": "50", "currency": "USD"},
            "realizations": events or [],
        }
    )


def apply(
    database: sqlite3.Connection,
    key: str,
    assessment: Assessment,
    *,
    evidence: str = "",
    now: float = NOW,
) -> None:
    request = financial.request(database, key)
    assert request
    if request["state"] == "assessed":
        # Fixture: a subsequent financial-source observation requests the next revision.
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending' WHERE card_key=?",
            (key,),
        )
        request = financial.request(database, key)
        assert request
    session = uuid.uuid4().hex
    assert financial.start(database, key, request["revision"], session, now)
    if evidence:
        financial.remember(
            database,
            session,
            "receipt",
            evidence,
            now,
            (SourceRef(tool="email_read", resource="invoice-7"),),
        )
    financial.submit(database, session, assessment, now)


def test_partial_success_and_later_stage_of_same_portion_never_double_credit() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        event = {
            "event_id": "accepted-1",
            "allocation": "first-delivery",
            "amount_cents": 30000,
            "effective_at": NOW,
            "stage": "earned",
            "evidence": [{"source": "receipt", "quote": "order-7 earned 300 USD."}],
        }
        apply(database, first, finding(events=[event]), evidence="order-7 earned 300 USD.")
        apply(
            database,
            second,
            finding(events=[{**event, "event_id": "payment-1", "stage": "received"}]),
            evidence="order-7 earned 300 USD.",
        )
        summary = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert summary["in_play"] == [{"book": "grow", "currency": "USD", "amount_cents": 45000}]
        assert summary["realized"] == [{"book": "grow", "currency": "USD", "amount_cents": 30000}]


def test_same_party_independent_orders_and_accounts_do_not_merge() -> None:
    with closing(connect()) as database:
        for key, order in [
            (prepare(database), "order-7"),
            (prepare(database, order="order-8"), "order-8"),
            (prepare(database, account="another@example.test"), "order-7"),
        ]:
            apply(database, key, finding(order=order))
        summary = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert summary["in_play"] == [{"book": "grow", "currency": "USD", "amount_cents": 225000}]


def test_revised_shared_benefit_updates_all_card_figures_without_losing_history() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        apply(database, first, finding())
        revised = finding().model_dump(mode="json")
        revised["amount"]["direct_cost"] = "0"
        apply(database, second, Assessment.model_validate(revised))
        first_view = viewed(database, first)
        assert first_view and first_view["amount_cents"] == 80000
        second_view = viewed(database, second)
        assert second_view and second_view["amount_cents"] == 80000


def test_a_rate_stays_a_rate_and_only_a_supported_period_enters_totals() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["amount"].update(unit_amount="20", direct_cost="0", cadence="month", basis="estimated")
        data["evidence"] = [{"source": "receipt", "quote": "order-7 saves 20 USD each month."}]
        data["assumptions"] = ["A researched monthly saving; the source quantity is one month."]
        apply(
            database,
            key,
            Assessment.model_validate(data),
            evidence="order-7 saves 20 USD each month.",
        )
        assert viewed(database, key)["amount_cents"] == 2000
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"] == []
        assert (
            financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))[
                "unknown_aggregates"
            ]
            == 1
        )


def test_user_correction_changes_every_shared_card_and_totals_without_realization() -> None:
    from atlas.store import financial_corrections

    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        apply(database, first, finding())
        apply(database, second, finding())
        assert financial_corrections.say(database, first, 60000, "USD", "grow", NOW)
        assert viewed(database, second)["amount_cents"] == 60000
        totals = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert totals["in_play"][0]["amount_cents"] == 60000
        assert totals["realized"] == []
        financial_corrections.say(database, first, None, None, None, NOW)
        assert viewed(database, second)["amount_cents"] == 75000


def test_different_category_cannot_claim_the_same_money_under_a_new_scope() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        apply(database, first, finding())
        data = finding().model_dump(mode="json")
        data["category"] = "save"
        data["identity"]["scope"] = "another description of this same fee"
        with pytest.raises(ValueError, match="category"):
            apply(database, second, Assessment.model_validate(data))


def test_a_changed_card_rejects_its_old_inflight_assessment() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = uuid.uuid4().hex
        assert financial.start(database, key, 1, session, NOW)
        card = approvals.find_card(database, key.removeprefix("approval:"))
        assert card
        approvals.revise(database, card.id, {**card.payload, "body": "order-7 is now withdrawn."})
        with pytest.raises(ValueError, match="stale"):
            financial.submit(database, session, finding(), NOW)
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"] == []


def test_a_source_change_after_dispatch_before_dependency_capture_invalidates_the_result() -> None:
    from atlas.source_refs import SourceRef
    from atlas.store.observations import Observation, receive
    from tests.store.work_origins import woken

    with closing(connect()) as database:
        key = prepare(database)
        session = uuid.uuid4().hex
        assert financial.start(database, key, 1, session, NOW)
        receipt = receive(
            database, Observation("mail.changed", "", "invoice-7", "new", NOW, {}), NOW
        )
        # The change went ahead to the run it wakes, as `events.enqueue` admits it.
        database.execute(
            "UPDATE proactive_observations SET task_id=?,admitted=1 WHERE id=?",
            (woken(database, directed=False).id, receipt.id),
        )
        financial.remember(
            database,
            session,
            "invoice",
            "order-7 pays 800 USD",
            NOW,
            (SourceRef(resource="invoice-7"),),
        )
        with pytest.raises(ValueError, match="stale|current"):
            financial.submit(database, session, finding(), NOW)


def test_an_estimate_cannot_turn_an_unsupported_price_into_money_by_adding_an_assumption() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["amount"]["unit_amount"] = "99999"
        data["amount"]["basis"] = "estimated"
        data["assumptions"] = ["Assume this user earns a high price."]
        with pytest.raises(ValueError, match="price|unit|comparable"):
            apply(database, key, Assessment.model_validate(data))


def test_a_quote_is_its_words_in_order_however_spaced_elided_or_misattributed() -> None:
    # Issue 66: DeepSeek elides with "..." and mistypes a call id's index (call_01_ for call_00_);
    # the passage is still the evidence it read, so it is accepted and cited where it really is.
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["evidence"] = [
            {"source": "card", "quote": "order-7 pays\n  800 USD ... costs 50 USD."},
            {"source": "call_01_receipt", "quote": "Invoice 7 ... paid in full"},
        ]
        apply(
            database,
            key,
            Assessment.model_validate(data),
            evidence="Invoice 7 for order-7 was paid in full on 3 November.",
        )
        stored = Assessment.model_validate_json(
            database.execute("SELECT assessment FROM financial_outcomes").fetchone()[0]
        )
        assert [e.source for e in stored.evidence] == ["card", "receipt"]


def test_a_passage_no_source_holds_is_refused_however_it_is_elided() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["evidence"] = [{"source": "card", "quote": "order-7 pays ... 900 USD"}]
        with pytest.raises(ValueError, match=r"Cite an exact passage.*order-7 pays \.\.\. 900 USD"):
            apply(database, key, Assessment.model_validate(data))


def test_a_refund_in_a_later_month_is_negative_and_does_not_reopen_a_finished_goal() -> None:
    from datetime import datetime

    later = datetime(2026, 11, 2, tzinfo=UTC).timestamp()
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        event = {
            "event_id": "paid-7",
            "allocation": "fee",
            "amount_cents": 75000,
            "effective_at": NOW,
            "stage": "received",
            "evidence": [{"source": "receipt", "quote": "order-7 received 750 USD."}],
        }
        apply(database, first, finding(events=[event]), evidence="order-7 received 750 USD.")
        data = finding(
            events=[
                {
                    **event,
                    "event_id": "refund-7",
                    "amount_cents": -10000,
                    "effective_at": later,
                    "stage": "reversal",
                    "evidence": [{"source": "receipt", "quote": "order-7 refunded 100 USD."}],
                }
            ]
        ).model_dump(mode="json")
        apply(
            database,
            second,
            Assessment.model_validate(data),
            evidence="order-7 refunded 100 USD.",
            now=later,
        )
        totals = financial.summary(database, month_of("2026-11", now=later, zone=UTC))
        assert totals["in_play"] == []
        assert totals["realized"] == [{"book": "grow", "currency": "USD", "amount_cents": -10000}]


def viewed(database: sqlite3.Connection, key: str) -> dict[str, Any]:
    return financial.views(database, [key])[key]


def test_contradictory_research_can_reclassify_an_existing_unrealized_benefit() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        apply(database, first, finding())
        apply(database, second, finding())
        card = approvals.find_card(database, first.removeprefix("approval:"))
        assert card
        approvals.revise(
            database,
            card.id,
            {**card.payload, "body": "order-7 was a nonbinding practice exercise with no payment."},
        )
        answer = Assessment.model_validate(
            {
                "category": "answer",
                "reason": "The underlying work has no financial result.",
                "goal": "Explain the practice exercise",
                "success_condition": "The practice question is answered.",
                "evidence": [
                    {
                        "source": "card",
                        "quote": "order-7 was a nonbinding practice exercise with no payment.",
                    }
                ],
            }
        )
        apply(database, first, answer)
        assert viewed(database, first)["category"] == "answer"
        assert viewed(database, second)["category"] == "answer"
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"] == []


def test_researched_cross_account_aliases_link_to_one_existing_financial_benefit() -> None:
    import json

    from atlas.source_refs import SourceRef

    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        request = financial.request(database, second)
        assert request
        session = uuid.uuid4().hex
        assert financial.start(database, second, request["revision"], session, NOW)
        portfolio = json.dumps(
            {"outcome_id": existing, "resource": "order-7", "goal": "Deliver the order"}
        )
        financial.remember(
            database,
            session,
            "matched-history",
            portfolio,
            NOW,
            (SourceRef(tool="SearchFinancialFindings"),),
        )
        data = finding().model_dump(mode="json")
        data["identity"].update(
            source="matched-history",
            existing_outcome=existing,
            match_reason="Both records identify the same order and fee.",
            match_evidence=[
                {"source": "matched-history", "quote": "order-7"},
                {"source": "card", "quote": "order-7 pays 800 USD; direct costs 50 USD."},
            ],
        )
        financial.submit(database, session, Assessment.model_validate(data), NOW)
        assert viewed(database, second)["outcome_id"] == existing
        assert (
            financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"][0][
                "amount_cents"
            ]
            == 75000
        )


def test_unknown_value_accepts_a_user_figure_and_clear_restores_latest_research() -> None:
    from atlas.store import financial_corrections

    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data.update(amount=None, unknown_reason="No supported contract price.")
        apply(database, key, Assessment.model_validate(data))
        assert financial_corrections.say(database, key, 60000, "USD", "grow", NOW)
        assert viewed(database, key)["amount_cents"] == 60000
        updated = finding().model_dump(mode="json")
        updated["amount"]["direct_cost"] = "0"
        apply(database, key, Assessment.model_validate(updated))
        assert viewed(database, key)["amount_cents"] == 60000
        financial_corrections.say(database, key, None, None, None, NOW)
        assert viewed(database, key)["amount_cents"] == 80000


def test_unknown_effective_date_can_be_resolved_without_crediting_the_portion_twice() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        event = dict(
            event_id="earned",
            allocation="fee",
            amount_cents=30000,
            effective_at=None,
            stage="earned",
            evidence=[dict(source="receipt", quote="order-7 earned 300 USD.")],
        )
        apply(database, key, finding(events=[event]), evidence="order-7 earned 300 USD.")
        month = month_of("2026-10", now=NOW, zone=UTC)
        assert financial.summary(database, month)["realized"] == []
        correction = {
            **event,
            "event_id": "dated",
            "stage": "correction",
            "corrects_event": "earned",
            "effective_at": NOW,
        }
        apply(database, key, finding(events=[correction]), evidence="order-7 earned 300 USD.")
        totals = financial.summary(database, month)
        assert totals["realized"] == [dict(book="grow", currency="USD", amount_cents=30000)]
        assert totals["in_play"] == [dict(book="grow", currency="USD", amount_cents=45000)]
        apply(database, key, finding(events=[correction]), evidence="order-7 earned 300 USD.")
        assert financial.summary(database, month) == totals


def test_estimate_cannot_invent_hours_or_duration_in_its_assumptions() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["amount"].update(quantity="160", basis="estimated")
        data["assumptions"] = ["Assume a full month of work."]
        with pytest.raises(ValueError, match="quantity|input"):
            apply(database, key, Assessment.model_validate(data))


def test_deleted_card_retains_the_monthly_realization_breakdown() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence=[dict(source="receipt", quote="order-7 paid 300 USD.")],
        )
        apply(database, key, finding(events=[event]), evidence="order-7 paid 300 USD.")
        database.execute("DELETE FROM approvals WHERE id=?", (key.removeprefix("approval:"),))
        totals = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert totals["in_play"] == []
        assert sum(o["realized_cents"] for o in totals["outcomes"]) == 30000
        assert all(o["remaining_cents"] == 0 for o in totals["outcomes"])


def test_received_evidence_cannot_relabel_an_already_earned_portion_for_more_credit() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        event = dict(
            event_id="earned",
            allocation="delivery-earned",
            amount_cents=30000,
            effective_at=NOW - 100,
            stage="earned",
            evidence=[dict(source="receipt", quote="order-7 delivery-earned earned 300 USD.")],
        )
        apply(
            database,
            first,
            finding(events=[event]),
            evidence="order-7 delivery-earned earned 300 USD.",
        )
        later = {
            **event,
            "event_id": "paid",
            "allocation": "delivery-received",
            "effective_at": NOW,
            "stage": "received",
            "evidence": [
                dict(source="receipt", quote="order-7 delivery-received received 300 USD.")
            ],
        }
        with pytest.raises(ValueError, match="portion|allocation"):
            apply(
                database,
                second,
                finding(events=[later]),
                evidence="order-7 delivery-received received 300 USD.",
            )


def test_an_authored_context_statement_cannot_prove_realization() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        request = financial.request(database, key)
        assert request
        session = uuid.uuid4().hex
        financial.start(database, key, request["revision"], session, NOW)
        financial.remember(database, session, "context", "order-7 paid 300 USD.", NOW)
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence=[dict(source="context", quote="order-7 paid 300 USD.")],
        )
        with pytest.raises(ValueError, match="source|read|proof"):
            financial.submit(database, session, finding(events=[event]), NOW)


def test_profile_assumptions_change_fences_inflight_and_resurfaces_active_research() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        session = uuid.uuid4().hex
        financial.start(database, key, 1, session, NOW)
        financial.bind_profile(database, session, "old-profile")
        with pytest.raises(ValueError, match="Profile facts changed"):
            financial.check_profile(database, session, "current-profile")
        with pytest.raises(ValueError, match="stale"):
            financial.submit(database, session, finding(), NOW)
        assert any(r["card_key"] == key for r in financial.due(database, NOW))


def test_finite_recurring_portions_keep_currencies_separate_and_reject_future_credit() -> None:
    with closing(connect()) as database:
        apply(database, prepare(database), finding())
        key = prepare(database, order="subscription-2")
        data = finding(order="subscription-2").model_dump(mode="json")
        data.update(
            category="save",
            evidence=[
                dict(source="receipt", quote="subscription-2 saves 20 EUR per month for 1 month.")
            ],
        )
        data["amount"].update(
            unit_amount="20",
            direct_cost="0",
            currency="EUR",
            cadence="month",
            aggregate_quantity="1",
            period_start=NOW,
            period_end=NOW + 30 * 86400,
        )
        apply(
            database,
            key,
            Assessment.model_validate(data),
            evidence="subscription-2 saves 20 EUR per month for 1 month.",
        )
        totals = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
        assert totals["in_play"] == [
            dict(book="grow", currency="USD", amount_cents=75000),
            dict(book="save", currency="EUR", amount_cents=2000),
        ]
        data["realizations"] = [
            dict(
                event_id="future",
                allocation="november",
                amount_cents=2000,
                effective_at=NOW + 86400,
                stage="received",
                evidence=data["evidence"],
            )
        ]
        with pytest.raises(ValueError, match="Future"):
            apply(
                database,
                key,
                Assessment.model_validate(data),
                evidence="subscription-2 saves 20 EUR per month for 1 month.",
            )


def test_realization_uses_the_users_month_at_a_timezone_boundary() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    boundary = datetime(2026, 10, 1, 1, tzinfo=UTC).timestamp()
    with closing(connect()) as database:
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=boundary,
            stage="received",
            evidence=[dict(source="receipt", quote="order-7 paid 300 USD.")],
        )
        apply(
            database, prepare(database), finding(events=[event]), evidence="order-7 paid 300 USD."
        )
        assert (
            financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["realized"][0][
                "amount_cents"
            ]
            == 30000
        )
        assert (
            financial.summary(
                database, month_of("2026-10", now=NOW, zone=ZoneInfo("America/Los_Angeles"))
            )["realized"]
            == []
        )
        assert (
            financial.summary(
                database, month_of("2026-09", now=NOW, zone=ZoneInfo("America/Los_Angeles"))
            )["realized"][0]["amount_cents"]
            == 30000
        )


@pytest.mark.no_database
def test_legacy_upgrade_requeues_cards_without_importing_sent_face_values(
    tmp_path: "Path",
) -> None:
    from shutil import copyfile

    from atlas.store.db import MIGRATIONS, migrate, open_database

    old = tmp_path / "old-migrations"
    old.mkdir()
    current = "202610171530_card_financial_research.sql"
    # A legacy profile has only the migrations from before this one; later ones may build on it.
    for path in MIGRATIONS.iterdir():
        if path.is_file() and (path.suffix != ".sql" or path.name < current):
            copyfile(path, old / path.name)
    with closing(open_database()) as database:
        migrate(database, old)
        key = prepare(database, legacy=True)
        database.execute(
            "UPDATE approvals SET status='sent' WHERE id=?", (key.removeprefix("approval:"),)
        )
        database.commit()
        assert migrate(database) == sorted(
            path.name for path in MIGRATIONS.glob("*.sql") if path.name >= current
        )
        assert migrate(database) == []
        request = financial.request(database, key)
        assert request and request["state"] == "pending"
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["realized"] == []
        apply(database, key, finding())
        assert viewed(database, key)["amount_cents"] == 75000
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["realized"] == []


def test_comparable_estimation_uses_checked_arithmetic_without_inventing_an_observed_price() -> (
    None
):
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        data["amount"].update(
            unit_amount="150",
            direct_cost="0",
            method="mean",
            comparables=["100", "200"],
            comparability="Same delivery scope and currency.",
            basis="estimated",
        )
        data.update(
            evidence=[
                dict(
                    source="receipt",
                    quote="order-7 comparable fees were 100 USD and 200 USD for the same scope.",
                )
            ],
            assumptions=[
                "Comparable completed deliveries support the conditional fee; this order has no"
                " quoted fee."
            ],
        )
        apply(
            database,
            key,
            Assessment.model_validate(data),
            evidence="order-7 comparable fees were 100 USD and 200 USD for the same scope.",
        )
        assert viewed(database, key)["amount_cents"] == 15000
        assert (
            financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"][0][
                "amount_cents"
            ]
            == 15000
        )


def test_new_recurring_period_extends_evidenced_coverage_under_the_same_benefit() -> None:
    later = NOW + 33 * 86400
    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        quote = "order-7 lower bill saves 20 USD per month; 1 month confirmed."
        data.update(category="save", evidence=[dict(source="receipt", quote=quote)])
        data["identity"]["period"] = "October"
        data["amount"].update(
            unit_amount="20",
            direct_cost="0",
            cadence="month",
            aggregate_quantity="1",
            period_start=NOW,
            period_end=NOW + 30 * 86400,
        )
        event = dict(
            event_id="october-bill",
            coverage_start=NOW,
            coverage_end=NOW + 30 * 86400,
            allocation="October",
            amount_cents=2000,
            effective_at=NOW,
            stage="received",
            evidence=data["evidence"],
        )
        data["realizations"] = [event]
        apply(database, key, Assessment.model_validate(data), evidence=quote)
        outcome = viewed(database, key)["outcome_id"]
        next_quote = (
            "order-7 lower bill saves 20 USD per month; 2 months confirmed, including November."
        )
        data["identity"]["period"] = "November"
        data["amount"].update(aggregate_quantity="2", period_end=later + 30 * 86400)
        data.update(
            evidence=[dict(source="receipt", quote=next_quote)],
            realizations=[],
            reopen_evidence=dict(source="receipt", quote=next_quote),
        )
        apply(database, key, Assessment.model_validate(data), evidence=next_quote, now=later)
        month = month_of("2026-11", now=later, zone=UTC)
        assert viewed(database, key)["outcome_id"] == outcome
        assert viewed(database, key)["amount_cents"] == 2000
        assert financial.summary(database, month)["in_play"] == [
            dict(book="save", currency="USD", amount_cents=2000)
        ]
        data["realizations"] = [
            {
                **event,
                "event_id": "november-bill",
                "coverage_start": later,
                "coverage_end": later + 30 * 86400,
                "allocation": "November",
                "effective_at": later,
                "evidence": data["evidence"],
            }
        ]
        apply(database, key, Assessment.model_validate(data), evidence=next_quote, now=later)
        assert financial.summary(database, month)["realized"] == [
            dict(book="save", currency="USD", amount_cents=2000)
        ]
        assert financial.summary(database, month)["in_play"] == []


def test_a_later_chat_turn_cannot_replace_the_card_authors_authority_or_stop() -> None:
    from atlas.store import financial_evidence, tasks
    from tests.store.work_origins import asked

    with closing(connect()) as database:
        original = asked(database, "Prepare this reply using only the connected mailbox.", now=NOW)
        card = approvals.create_card(
            database,
            session_id=original.session_id,
            tool_call_id="draft",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload=dict(
                to=["client@example.test"],
                subject="Order",
                body="order-7 pays 800 USD; direct costs 50 USD.",
            ),
            summary="Reply",
            now=NOW,
        )
        message = sessions.add_message(
            database,
            original.session_id,
            sessions.Message("user", "Do something unrelated."),
            now=NOW + 1,
        )
        later = tasks.begin(
            database,
            session_id=original.session_id,
            message_id=message,
            instruction="Do something unrelated.",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=NOW + 1,
        )
        assert later.id != original.id
        source = financial_evidence.origin_task(database, "approval", card.id)
        assert source and source.id == original.id
        tasks.stop(database, original.id, now=NOW + 2)
        assert not financial.start(database, "approval:" + card.id, 1, uuid.uuid4().hex, NOW + 2)


def test_a_list_of_cards_reads_its_money_in_the_same_few_queries_as_one_card() -> None:
    with closing(connect()) as database:
        keys = [prepare(database, order=f"order-{n}") for n in range(5)]
        for n, key in enumerate(keys):
            quote = f"order-{n} earned 300 USD."
            event = {
                "event_id": f"earned-{n}",
                "allocation": "fee",
                "amount_cents": 30000,
                "effective_at": NOW,
                "stage": "earned",
                "evidence": [{"source": "receipt", "quote": quote}],
            }
            apply(database, key, finding(order=f"order-{n}", events=[event]), evidence=quote)
        statements: list[str] = []
        database.set_trace_callback(statements.append)

        together = financial.views(database, keys)
        many = len(statements)
        statements.clear()
        financial.views(database, keys[:1])

        assert many == len(statements)
        database.set_trace_callback(None)
        assert together == {key: viewed(database, key) for key in keys}
        assert together[keys[0]]["history"][0]["event_id"] == "earned-0"
        assert together[keys[0]]["remaining_cents"] == 45000


@pytest.mark.parametrize("wait", ["stalled", "provider-exhausted"])
def test_research_whose_job_paused_with_no_one_to_carry_it_on_is_retried(wait: waits.Wait) -> None:
    # Live 2026-10-20 two research jobs sat paused for good and their cards' Grow/Save line read
    # "researching" ever after: research runs in the background, so no rep sees a Try again.
    from atlas.store import financial_recovery, tasks

    with closing(connect()) as database:
        key = prepare(database)
        session = uuid.uuid4().hex
        assert financial.start(database, key, 1, session, NOW)
        sessions.create_session(database, session, source="job", model="test", now=NOW)
        job = tasks.begin(
            database,
            session_id=session,
            message_id=1,
            instruction="Assess the prepared card.",
            trigger="job",
            toolset="financial",
            owner="runner",
            now=NOW,
        )
        tasks.finish(database, job, "waiting", now=NOW, wait_reason=wait)

        recovered = financial_recovery.maintain(database, {session}, NOW + 1)

        assert viewed(database, key)["status"] == "retry"
        assert recovered.stop_tasks == (job.id,)
        stopped = tasks.find(database, job.id)
        assert stopped is not None and stopped.status == "stopped"


def _slack_evidence(database: sqlite3.Connection, key: str) -> tuple[str, str]:
    """A research session for `key` that read a Slack message: its session and Slack's id."""
    from atlas.store.connections import save_connection

    slack = save_connection(
        database, provider="slack", address="rep@acme.test", name="Rep", scopes=(), now=NOW
    )
    request = financial.request(database, key)
    assert request
    session = uuid.uuid4().hex
    assert financial.start(database, key, request["revision"], session, NOW)
    financial.remember(
        database,
        session,
        "receipt",
        "order-7 pays 800 USD; direct costs 50 USD.",
        NOW,
        (SourceRef(tool="ReadSlackConversation", connection_id=slack.id, resource="C1:1.0"),),
    )
    return session, slack.id


def test_evidence_from_an_app_that_needs_reconnecting_keeps_the_research_going() -> None:
    """One card's every step failed for hours on 2026-10-22, email and web searches included,
    because one piece of its evidence came from Slack, which had lost its sign-in."""
    from atlas.store import financial_evidence
    from atlas.store.connections import find_connection, mark_needs_reconnect

    with closing(connect()) as database:
        key = prepare(database)
        session, slack = _slack_evidence(database, key)
        mark_needs_reconnect(database, find_connection(database, slack), "Slack signed out.")

        financial_evidence.fence(database, session)
        financial.submit(database, session, finding(), NOW)

        uncertainty = viewed(database, key)["assessment"]["uncertainty"]
        assert "Slack" in uncertainty and "reconnect" in uncertainty


def test_evidence_from_an_app_the_user_removed_stops_the_research() -> None:
    from atlas.store import financial_evidence
    from atlas.store.connections import delete_connection

    with closing(connect()) as database:
        key = prepare(database)
        session, slack = _slack_evidence(database, key)
        delete_connection(database, slack)

        with pytest.raises(ValueError, match="removed"):
            financial_evidence.fence(database, session)


QUOTE = "40,000 tonnes of Cedar Fork credits for a total of 740000 USD."


def halvard(resource: str) -> Assessment:
    """Research finding the Halvard quote worth $740,000, naming the deal's record `resource`."""
    return Assessment.model_validate(
        {
            "category": "grow",
            "reason": "Halvard buys the credits at the quoted floor.",
            "goal": "Close the Halvard quote",
            "success_condition": "Halvard sends the PO.",
            "identity": {"resource": resource, "scope": "carbon credits"},
            "evidence": [{"source": "card", "quote": QUOTE}],
            "amount": {"unit_amount": "740000", "currency": "USD"},
        }
    )


def work_that_prepared(database: sqlite3.Connection, draft: str, text: str) -> str:
    """Atlas's own work that prepared the draft `draft` names, its result card saying `text`;
    the result card's key."""
    from atlas.store import action_reviews, execution_cards, tasks

    card = approvals.find_card(database, draft.removeprefix("approval:"))
    assert card
    task = tasks.begin(
        database,
        session_id=card.session_id,
        message_id=1,
        instruction="Look at what's new",
        trigger="event",
        toolset="proactive",
        owner="runner",
        now=NOW,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
        "origin_id) VALUES(?,NULL,?,?,?,?)",
        (task.id, "Halvard will proceed", NOW, "event", "observation"),
    )
    action_reviews.bind(database, card.id, task)
    execution_cards.communicate(
        database,
        task.id,
        title="Halvard will proceed at the floor",
        text=text,
        category="grow",
        reason="The quote closes the deal.",
        quiet=False,
    )
    return f"execution:{task.id}"


def _in_play(database: sqlite3.Connection) -> list[dict[str, Any]]:
    return financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"]


def test_a_draft_and_the_work_that_prepared_it_put_one_deal_in_play_once() -> None:
    # Live 2026-10-24: Home's header said "$740,000 in play" (the waiting draft to Ingrid, the
    # money of the cards waiting) while the line under it said "Grow $1,480,000": that draft plus
    # the result card of the work that prepared it, researched as a second benefit.
    with closing(connect()) as database:
        draft = prepare(database, order="Halvard quote", body=f"Ingrid, {QUOTE}")
        work = work_that_prepared(database, draft, f"Halvard PO will follow: {QUOTE}")
        apply(database, draft, halvard("Halvard quote"))
        apply(database, work, halvard("Halvard PO"))
        assert viewed(database, draft)["outcome_id"] != viewed(database, work)["outcome_id"]

        # The header's figure: what the waiting draft puts in play.
        assert viewed(database, draft)["remaining_cents"] == 74_000_000
        # The line's figure: everything in play.
        assert _in_play(database) == [
            {"book": "grow", "currency": "USD", "amount_cents": 74_000_000}
        ]
        # What makes it up says the same one figure.
        behind = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["outcomes"]
        assert sum(o["remaining_cents"] or 0 for o in behind) == 74_000_000


def test_work_whose_drafts_carry_no_money_keeps_its_own_figure_in_play() -> None:
    with closing(connect()) as database:
        draft = prepare(database, order="Halvard call", body="Ingrid, can we talk on Thursday?")
        work = work_that_prepared(database, draft, f"Halvard PO will follow: {QUOTE}")
        no_money = Assessment.model_validate(
            {
                "category": "answer",
                "reason": "Arranging a call has no money of its own.",
                "goal": "Book the call",
                "success_condition": "Ingrid accepts a time.",
                "evidence": [{"source": "card", "quote": "can we talk on Thursday?"}],
            }
        )
        apply(database, draft, no_money)
        apply(database, work, halvard("Halvard PO"))

        assert viewed(database, work)["remaining_cents"] == 74_000_000
        assert _in_play(database) == [
            {"book": "grow", "currency": "USD", "amount_cents": 74_000_000}
        ]


def test_a_card_the_user_hasnt_seen_is_researched_only_once_it_shows() -> None:
    from atlas.store import execution_cards

    with closing(connect()) as database:
        draft = prepare(database, order="Halvard quote", body=f"Ingrid, {QUOTE}")
        work = work_that_prepared(database, draft, f"Halvard PO will follow: {QUOTE}")
        database.execute("UPDATE financial_cards SET state='assessed' WHERE card_key=?", (draft,))
        hidden = database.execute(
            "SELECT visible FROM execution_cards WHERE task_id=?", (work.split(":", 1)[1],)
        ).fetchone()[0]
        assert hidden == 0
        assert [r["card_key"] for r in financial.due(database, NOW)] == []
        execution_cards.surface(database, work.split(":", 1)[1], NOW)
        assert [r["card_key"] for r in financial.due(database, NOW)] == [work]


def test_a_question_card_is_researched_once_it_shows_as_any_shown_card() -> None:
    # A question card on Needs you carries its Grow, Save or Answer tag
    # (.scratch/home-today-output/issues/09-question-cards-carry-their-tag.md).
    from atlas.store import execution_cards, tasks

    with closing(connect()) as database:
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="chat", model="test", now=NOW)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=1,
            instruction="Look at what's new",
            trigger="event",
            toolset="proactive",
            owner="runner",
            now=NOW,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,?,?)",
            (task.id, "Which tier should Halvard's quote use?", NOW, "event", "observation"),
        )
        questions = {"questions": [{"question": "Which tier?", "options": ["Starter", "Growth"]}]}
        financial.prepared_question(database, task.id, questions)
        assert financial.due(database, NOW) == []
        execution_cards.surface(database, task.id, NOW)
        assert [r["card_key"] for r in financial.due(database, NOW)] == [f"execution:{task.id}"]


def test_how_it_was_worked_out_reads_in_plain_words() -> None:
    """Live 2026-11-03 How? showed "(22500 / 1) × 1 − (0 / 1) baseline … Finite summary quantity:
    None. Comparable method: direct": the engine's arithmetic, not words for the user."""
    once = financial.explanation(finding(), {})["calculation"]
    assert once == "$800, less $50 in direct costs: $750, once. Read from the source."

    monthly = Assessment.model_validate(
        {
            **finding().model_dump(mode="json"),
            "amount": {
                "unit_amount": "120",
                "quantity": "3",
                "baseline": "60",
                "currency": "EUR",
                "cadence": "month",
                "aggregate_quantity": "12",
                "period_start": NOW,
                "period_end": NOW + 365 * 86400,
                "basis": "estimated",
            },
        }
    )
    said = financial.explanation(monthly, {})["calculation"]
    assert said == (
        "€120 each for 3, less €60 it would have been anyway: €300 a month, for 12"
        " months. An estimate."
    )
    for internal in ("None", "baseline", "divisor", "Finite", "Comparable method", "/ 1"):
        assert internal not in once + said
