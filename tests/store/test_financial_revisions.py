"""Financial revisions retain one principal and ignore nonmaterial authored JSON changes."""

import json
from contextlib import closing

import pytest

from atlas.store import approvals, financial
from atlas.store.db import connect
from tests.store.test_financial import NOW, apply, finding, prepare


def test_a_timing_transfer_cannot_itself_become_an_independent_correction_anchor() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        proof = "order-7 paid 300 USD."
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence=[dict(source="receipt", quote=proof)],
        )
        apply(database, key, finding(events=[event]), evidence=proof)
        correction = {
            **event,
            "event_id": "dated",
            "stage": "correction",
            "corrects_event": "paid",
            "effective_at": NOW - 86400,
        }
        apply(database, key, finding(events=[correction]), evidence=proof)
        with pytest.raises(ValueError, match="original|recognition"):
            apply(
                database,
                key,
                finding(
                    events=[
                        {
                            **correction,
                            "event_id": "wrong-anchor",
                            "corrects_event": "dated",
                            "effective_at": NOW - 2 * 86400,
                        }
                    ]
                ),
                evidence=proof,
            )


def test_json_member_order_and_financial_annotations_do_not_request_new_authored_research() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        card = approvals.find_card(database, key.removeprefix("approval:"))
        assert card
        payload = dict(reversed(list(card.payload.items())))
        database.execute(
            "UPDATE approvals SET payload=? WHERE id=?", (json.dumps(payload), card.id)
        )
        current = financial.request(database, key)
        assert current and current["revision"] == 1
        database.commit()
        apply(database, key, finding())
        database.execute("UPDATE approvals SET status=status WHERE id=?", (card.id,))
        current = financial.request(database, key)
        assert current and current["state"] == "assessed" and current["revision"] == 1


def test_reworded_same_stage_cannot_claim_the_same_equal_value_portion_again() -> None:
    with closing(connect()) as database:
        first, second = prepare(database), prepare(database)
        event = dict(
            event_id="earned",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="earned",
            evidence=[dict(source="receipt", quote="order-7 earned 300 USD.")],
        )
        apply(database, first, finding(events=[event]), evidence="order-7 earned 300 USD.")
        changed = {
            **event,
            "event_id": "another-observation",
            "allocation": "fee-renamed",
            "evidence": [dict(source="receipt", quote="order-7 work completed for 300 USD.")],
        }
        with pytest.raises(ValueError, match="portion|allocation"):
            apply(
                database,
                second,
                finding(events=[changed]),
                evidence="order-7 work completed for 300 USD.",
            )


def test_disproved_category_reverses_credit_without_money_on_answer() -> None:
    from datetime import UTC

    from atlas.store.financial_models import Assessment
    from atlas.store.month_worth import month_of
    from tests.store.test_financial import viewed

    with closing(connect()) as database:
        key = prepare(database)
        proof = "order-7 paid 300 USD."
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence=[dict(source="receipt", quote=proof)],
        )
        apply(database, key, finding(events=[event]), evidence=proof)
        data = finding().model_dump(mode="json")
        contrary = "order-7 payment of 300 USD was an error and was reversed; no financial benefit."
        data.update(
            category="answer",
            amount=None,
            reason="The payment was misattributed.",
            evidence=[dict(source="receipt", quote=contrary)],
            realizations=[
                {
                    **event,
                    "event_id": "reversed",
                    "stage": "reversal",
                    "amount_cents": -30000,
                    "evidence": [dict(source="receipt", quote=contrary)],
                }
            ],
        )
        apply(database, key, Assessment.model_validate(data), evidence=contrary)
        assert viewed(database, key)["category"] == "answer"
        assert viewed(database, key)["amount_cents"] is None
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["realized"] == []


def test_minor_unit_inputs_are_converted_before_checked_net_arithmetic_and_correction() -> None:
    from atlas.store import financial_corrections
    from atlas.store.financial_models import Assessment
    from tests.store.test_financial import viewed

    with closing(connect()) as database:
        key = prepare(database)
        data = finding().model_dump(mode="json")
        quote = "order-7 price 1001 cents, quantity 3, baseline 200 cents and costs 101 cents, USD."
        data.update(evidence=[dict(source="receipt", quote=quote)])
        data["amount"].update(
            unit_amount="1001",
            unit_divisor=100,
            quantity="3",
            baseline="200",
            baseline_divisor=100,
            direct_cost="101",
            cost_divisor=100,
        )
        apply(database, key, Assessment.model_validate(data), evidence=quote)
        assert viewed(database, key)["amount_cents"] == 2702
        assert financial_corrections.say(database, key, 2000, "USD", "grow", NOW)
        assert viewed(database, key)["amount_cents"] == 2000


def test_json_source_passages_keep_keys_and_decoded_text_for_exact_citations() -> None:
    from atlas.store import financial_evidence

    with closing(connect()) as database:
        key = prepare(database)
        financial.start(database, key, 1, "research", NOW)
        financial.remember(
            database, "research", "invoice", '{"amount_cents": 1001, "name": "order-7"}', NOW
        )
        assert '"amount_cents": 1001' in financial_evidence.sources(database, "research")["invoice"]


def test_realization_accepts_evidenced_cents_without_scaling_credit_twice() -> None:
    from datetime import UTC

    from atlas.store.month_worth import month_of

    with closing(connect()) as database:
        key = prepare(database)
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence_divisor=100,
            evidence=[dict(source="receipt", quote="order-7 paid 30000 cents, USD.")],
        )
        apply(database, key, finding(events=[event]), evidence="order-7 paid 30000 cents, USD.")
        assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["realized"] == [
            dict(book="grow", currency="USD", amount_cents=30000)
        ]


def test_idle_financial_recovery_skips_write_transactions_until_work_or_pruning_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sqlite3
    from collections.abc import Generator
    from contextlib import contextmanager

    from atlas.store import financial_recovery

    txns = 0
    real_txn = financial_recovery.transaction

    @contextmanager
    def counted_txn(db: sqlite3.Connection) -> Generator[None]:
        nonlocal txns
        txns += 1
        with real_txn(db):
            yield

    monkeypatch.setattr(financial_recovery, "transaction", counted_txn)

    with closing(connect()) as database:
        first = financial_recovery.maintain(database, set(), NOW)
        assert first == financial_recovery.Recovery(0, frozenset(), ())
        assert txns == 0

        key = prepare(database)
        assert financial.start(database, key, 1, "research-1", NOW)
        recovered = financial_recovery.maintain(database, set(), NOW)
        assert txns == 1
        assert recovered.sessions == frozenset()
        request = financial.request(database, key)
        assert request and request["state"] == "retry"

        again = financial_recovery.maintain(database, set(), NOW)
        assert again == recovered
        assert txns == 1


def test_active_card_preparation_waits_without_permanently_ignoring_the_card() -> None:
    from atlas.store import action_reviews, sessions, tasks

    with closing(connect()) as database:
        key = prepare(database)
        card = approvals.find_card(database, key.removeprefix("approval:"))
        assert card
        message = sessions.add_message(
            database, card.session_id, sessions.Message("user", "Prepare a follow-up"), now=NOW
        )
        task = tasks.begin(
            database,
            session_id=card.session_id,
            message_id=message,
            instruction="Prepare a follow-up",
            trigger="chat",
            toolset="chat",
            owner="author",
            now=NOW,
        )
        action_reviews.bind(database, card.id, task)
        assert tasks.start_step(database, task, card.tool_call_id, "email_prepare", "{}")
        assert not financial.start(database, key, 1, "too-early", NOW)
        pending = financial.request(database, key)
        assert pending and pending["state"] == "pending" and pending["eligible"]
        assert pending["attempts"] == 0
        tasks.complete_step(database, task, card.tool_call_id, "Prepared")
        apply(database, key, finding())
        assessed = financial.request(database, key)
        assert assessed and assessed["state"] == "assessed"


def test_unrelated_cent_amount_cannot_rescale_a_dollar_baseline() -> None:
    from atlas.store.financial_models import Assessment

    with closing(connect()) as database:
        key = prepare(database)
        quote = "order-7 pays 800 USD; displaced earnings baseline 500 USD; metadata fee 1 cent."
        data = finding().model_dump(mode="json")
        data.update(evidence=[dict(source="receipt", quote=quote)])
        data["amount"].update(baseline="500", baseline_divisor=100, direct_cost="0")
        with pytest.raises(ValueError, match="denomination"):
            apply(database, key, Assessment.model_validate(data), evidence=quote)


def test_unrelated_cent_amount_cannot_rescale_a_realized_dollar_amount() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        quote = "order-7 received 30000 USD; metadata fee 1 cent."
        event = dict(
            event_id="paid",
            allocation="fee",
            amount_cents=30000,
            effective_at=NOW,
            stage="received",
            evidence_divisor=100,
            evidence=[dict(source="receipt", quote=quote)],
        )
        with pytest.raises(ValueError, match="denomination"):
            apply(database, key, finding(events=[event]), evidence=quote)
