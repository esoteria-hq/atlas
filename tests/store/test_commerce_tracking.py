"""Store tests for 4-stage delivery scan folding, bounded Buy then watches, and spend savings."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import commerce_tracking
from atlas.store.commerce_tracking import (
    DeliveryInput,
    SpendEventInput,
    WatchInput,
    WatchObservation,
)
from atlas.store.db import connect

NOW = 1_800_000_000.0  # 2027-01-15 UTC


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_upsert_delivery_folds_superseded_scans_without_duplicating_rows(
    database: sqlite3.Connection,
) -> None:
    first = commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Fellow",
            order_number="FLW-4012",
            item_summary="Stagg EKG Pro Kettle (Matte Black)",
            carrier="UPS",
            tracking_url="https://www.ups.com/track?tracknum=1Z999AA101",
            stage="ordered",
            status_headline="Order placed",
            arrival_text="Expected Fri Jan 19",
            latest_scan="Portland, OR · 8:00 AM",
        ),
        now=NOW,
    )
    assert not first.folded_previous
    assert first.delivery.superseded_count == 0
    assert first.delivery.previous_updates == []

    second = commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Fellow",
            order_number="FLW-4012",
            item_summary="Stagg EKG Pro Kettle (Matte Black)",
            carrier="UPS",
            tracking_url="https://www.ups.com/track?tracknum=1Z999AA101",
            stage="shipped",
            status_headline="In transit",
            arrival_text="Expected Fri Jan 19",
            latest_scan="Oakland, CA · 2:15 PM",
        ),
        now=NOW + 3600,
    )
    assert second.folded_previous
    assert second.delivery.id == first.delivery.id
    assert second.delivery.superseded_count == 1
    assert second.delivery.previous_updates == ["ordered · Order placed (Portland, OR · 8:00 AM)"]

    third = commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Fellow",
            order_number="FLW-4012",
            item_summary="Stagg EKG Pro Kettle (Matte Black)",
            carrier="UPS",
            tracking_url="https://www.ups.com/track?tracknum=1Z999AA101",
            stage="out_for_delivery",
            status_headline="Out for delivery",
            arrival_text="Today by 7 PM",
            latest_scan="San Francisco, CA · 7:40 AM",
        ),
        now=NOW + 7200,
    )
    assert third.folded_previous
    assert third.delivery.id == first.delivery.id
    assert third.delivery.superseded_count == 2
    assert third.delivery.previous_updates == [
        "shipped · In transit (Oakland, CA · 2:15 PM)",
        "ordered · Order placed (Portland, OR · 8:00 AM)",
    ]

    # Re-ingesting the identical stage, headline, and scan is idempotent.
    repeat = commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Fellow",
            order_number="FLW-4012",
            item_summary="Stagg EKG Pro Kettle (Matte Black)",
            carrier="UPS",
            tracking_url="https://www.ups.com/track?tracknum=1Z999AA101",
            stage="out_for_delivery",
            status_headline="Out for delivery",
            arrival_text="Today by 7 PM",
            latest_scan="San Francisco, CA · 7:40 AM",
        ),
        now=NOW + 7300,
    )
    assert not repeat.folded_previous
    assert repeat.delivery.superseded_count == 2
    (row_count,) = database.execute("SELECT COUNT(*) FROM commerce_deliveries").fetchone()
    assert row_count == 1


def test_list_state_sorts_active_deliveries_before_delivered(
    database: sqlite3.Connection,
) -> None:
    commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Breville",
            order_number="BRV-100",
            item_summary="Bambino Plus Espresso Machine",
            carrier="FedEx",
            tracking_url="https://www.fedex.com/fedextrack/?trknbr=100",
            stage="delivered",
            status_headline="Delivered to front porch",
            latest_scan="Front porch · 1:10 PM",
        ),
        now=NOW + 500,
    )
    commerce_tracking.upsert_delivery(
        database,
        DeliveryInput(
            merchant="Hoka",
            order_number="HKA-200",
            item_summary="Clifton 9 Running Shoes (Size 10)",
            carrier="USPS",
            tracking_url="https://tools.usps.com/go/TrackConfirmAction?tLabels=200",
            stage="out_for_delivery",
            status_headline="Out for delivery",
            latest_scan="Local post office · 6:45 AM",
        ),
        now=NOW + 100,
    )

    state = commerce_tracking.list_state(database, now=NOW + 600)
    assert [(d.merchant, d.stage) for d in state.deliveries] == [
        ("Hoka", "out_for_delivery"),
        ("Breville", "delivered"),
    ]


def test_buy_then_watch_enforces_ceiling_seller_lock_and_expiry(
    database: sqlite3.Connection,
) -> None:
    watch = commerce_tracking.create_watch(
        database,
        WatchInput(
            kind="buy_then",
            title="Hoka Clifton 9 (Size 10)",
            merchant="Hoka",
            product_url="https://www.hoka.com/en/us/clifton-9",
            target_price_minor=13000,
            current_price_minor=14500,
            ceiling_price_minor=13500,
            currency="USD",
            seller_lock="Hoka",
            expires_at=NOW + 86400,
        ),
        now=NOW,
    )
    assert watch.status == "active"
    assert watch.ceiling_display == "$135.00"
    assert watch.current_display == "$145.00"

    # Over ceiling pauses the watch and asks Needs you without placing an order.
    over = commerce_tracking.evaluate_buy_then_watch(
        database,
        watch.id,
        WatchObservation(price_minor=14900, seller="Hoka", in_stock=True),
        now=NOW + 60,
    )
    assert over.outcome == "paused_over_ceiling"
    assert over.watch.status == "paused_over_ceiling"
    assert over.should_notify_needs_you
    assert not over.can_proceed
    assert "$149.00" in over.watch.last_note and "$135.00" in over.watch.last_note

    # Resume and verify seller lock mismatch also pauses into Needs you.
    resumed = commerce_tracking.toggle_watch(database, watch.id, active=True, now=NOW + 120)
    assert resumed.status == "active"
    wrong_seller = commerce_tracking.evaluate_buy_then_watch(
        database,
        watch.id,
        WatchObservation(price_minor=12500, seller="ThirdPartyOutlet", in_stock=True),
        now=NOW + 180,
    )
    assert wrong_seller.outcome == "paused_seller_mismatch"
    assert wrong_seller.watch.status == "paused_over_ceiling"
    assert wrong_seller.should_notify_needs_you
    assert not wrong_seller.can_proceed
    assert "ThirdPartyOutlet" in wrong_seller.watch.last_note

    # Resume and match within ceiling and seller lock -> triggers for Needs you approval.
    commerce_tracking.toggle_watch(database, watch.id, active=True, now=NOW + 240)
    matched = commerce_tracking.evaluate_buy_then_watch(
        database,
        watch.id,
        WatchObservation(price_minor=12900, seller="hoka", in_stock=True),
        now=NOW + 300,
    )
    assert matched.outcome == "triggered"
    assert matched.watch.status == "triggered"
    assert matched.should_notify_needs_you
    assert matched.can_proceed

    # An expired watch transitions to expired and refuses toggle resume.
    expiring = commerce_tracking.create_watch(
        database,
        WatchInput(
            kind="buy_then",
            title="Fellow Grinder",
            merchant="Fellow",
            product_url="https://fellowproducts.com/products/ode",
            ceiling_price_minor=34500,
            expires_at=NOW + 1000,
        ),
        now=NOW,
    )
    expired = commerce_tracking.evaluate_buy_then_watch(
        database,
        expiring.id,
        WatchObservation(price_minor=29900, seller="Fellow", in_stock=True),
        now=NOW + 1000,
    )
    assert expired.outcome == "expired"
    assert expired.watch.status == "expired"
    assert not expired.can_proceed
    with pytest.raises(ValueError):
        commerce_tracking.toggle_watch(database, expiring.id, active=True, now=NOW + 1001)


def test_toggle_watch_persists_expired_status_when_resuming_past_expiry(
    database: sqlite3.Connection,
) -> None:
    watch = commerce_tracking.create_watch(
        database,
        WatchInput(
            kind="buy_then",
            title="Fellow Ode Gen 2",
            merchant="Fellow",
            product_url="https://fellowproducts.com/products/ode-gen-2",
            ceiling_price_minor=34500,
            expires_at=NOW + 100,
        ),
        now=NOW,
    )
    paused = commerce_tracking.toggle_watch(database, watch.id, active=False, now=NOW + 10)
    assert paused.status == "paused"

    with pytest.raises(ValueError, match="expired"):
        commerce_tracking.toggle_watch(database, watch.id, active=True, now=NOW + 200)

    stored = [
        w for w in commerce_tracking.list_state(database, now=NOW + 200).watches if w.id == watch.id
    ]
    assert len(stored) == 1
    assert stored[0].status == "expired"
    assert stored[0].updated_at == NOW + 200


def test_spend_log_tracks_orders_and_sums_only_verified_savings_per_month(
    database: sqlite3.Connection,
) -> None:
    commerce_tracking.record_spend_event(
        database,
        SpendEventInput(
            kind="order",
            merchant="Northwind",
            item="Trail Jacket",
            amount_minor=18900,
            currency="USD",
            order_number="NW-901",
            proof_url="https://northwind.example/orders/NW-901",
        ),
        now=NOW,
    )
    commerce_tracking.record_spend_event(
        database,
        SpendEventInput(
            kind="promo_code",
            merchant="Northwind",
            item="TRAIL20 promo code",
            amount_minor=2000,
            currency="USD",
            order_number="NW-901",
            proof_url="https://northwind.example/orders/NW-901",
        ),
        now=NOW + 5,
    )
    commerce_tracking.record_spend_event(
        database,
        SpendEventInput(
            kind="price_match",
            merchant="Breville",
            item="Bambino Plus price adjustment",
            amount_minor=5000,
            currency="USD",
            order_number="BRV-55",
            proof_url="https://www.breville.com/orders/BRV-55",
        ),
        now=NOW + 10,
    )
    # Different month is excluded from current month total.
    commerce_tracking.record_spend_event(
        database,
        SpendEventInput(
            kind="subscription_cancel",
            merchant="NewsApp",
            item="Annual plan",
            amount_minor=9900,
            currency="USD",
        ),
        now=NOW - 40 * 86400,
    )

    assert commerce_tracking.monthly_savings_minor(database, now=NOW) == 7000
    state = commerce_tracking.list_state(database, now=NOW)
    assert state.monthly_savings_minor == 7000
    assert state.monthly_savings_display == "$70.00"
    entries = commerce_tracking.spend_log_entries(database, now=NOW)
    assert [entry.kind for entry in entries] == ["price_match", "promo_code", "order"]
