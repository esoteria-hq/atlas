"""WebSocket /ws tests for cart.* and commerce.* RPC methods and live broadcasts."""

from contextlib import closing
from datetime import timedelta

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import commerce_tracking
from atlas.store.commerce_tracking import SpendEventInput
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock

PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def test_cart_ws_lifecycle_broadcasts_and_ttl_expiry(rpc: Rpc, clock: MovableClock) -> None:
    session_id = rpc.call("session.create")["session_id"]

    empty = rpc.call("cart.list", {"session_id": session_id})
    assert empty == {"session_id": session_id, "total_count": 0, "groups": []}

    # Add first item with request_key and verify cart.changed broadcasts after RPC answer.
    req_id = rpc.send(
        "cart.add",
        {
            "request_key": "add-fellow-1",
            "session_id": session_id,
            "store_name": "Fellow",
            "store_domain": "fellowproducts.com",
            "product_name": "Stagg EKG Pro Kettle",
            "variant_label": "Matte Black",
            "product_url": "https://fellowproducts.com/products/stagg-ekg-pro",
            "unit_price_minor": 19500,
            "original_price_minor": 22500,
            "currency": "USD",
            "quantity": 1,
            "image_data_url": PNG_1X1,
        },
    )
    assert "cart.changed" not in rpc.before_answer(req_id)
    assert [e["type"] for e in rpc.received()] == ["cart.changed"]
    added = rpc.call("cart.list", {"session_id": session_id})
    assert added["total_count"] == 1
    assert added["groups"][0]["subtotal_display"] == "$195.00"

    # Repeating the same request_key returns the same result without incrementing quantity.
    replayed = rpc.call(
        "cart.add",
        {
            "request_key": "add-fellow-1",
            "session_id": session_id,
            "store_name": "Fellow",
            "store_domain": "fellowproducts.com",
            "product_name": "Stagg EKG Pro Kettle",
            "variant_label": "Matte Black",
            "product_url": "https://fellowproducts.com/products/stagg-ekg-pro",
            "unit_price_minor": 19500,
            "original_price_minor": 22500,
            "currency": "USD",
            "quantity": 1,
            "image_data_url": PNG_1X1,
        },
    )
    assert replayed["total_count"] == 1

    # Add a second store and update quantity.
    with_hoka = rpc.call(
        "cart.add",
        {
            "session_id": session_id,
            "store_name": "Hoka",
            "store_domain": "hoka.com",
            "product_name": "Clifton 9",
            "variant_label": "Size 10",
            "product_url": "https://www.hoka.com/en/us/clifton-9",
            "unit_price_minor": 14500,
            "quantity": 1,
        },
    )
    assert with_hoka["total_count"] == 2
    fellow_item_id = with_hoka["groups"][0]["items"][0]["id"]
    hoka_item_id = with_hoka["groups"][1]["items"][0]["id"]
    rpc.received()

    updated = rpc.call("cart.update", {"item_id": fellow_item_id, "quantity": 2})
    assert updated["total_count"] == 3
    assert updated["groups"][0]["subtotal_display"] == "$390.00"
    assert [e["type"] for e in rpc.received()] == ["cart.changed"]

    # Start and cancel store checkout.
    checkout = rpc.call(
        "cart.checkout",
        {"session_id": session_id, "store_domain": "fellowproducts.com", "cancel": False},
    )
    assert checkout["cart"]["groups"][0]["checking_out"] is True
    assert "Fellow" in checkout["prompt"]
    assert "2x Stagg EKG Pro Kettle (Matte Black)" in checkout["prompt"]
    assert [e["type"] for e in rpc.received()] == ["cart.changed"]

    cancelled = rpc.call(
        "cart.checkout",
        {"session_id": session_id, "store_domain": "fellowproducts.com", "cancel": True},
    )
    assert cancelled["cart"]["groups"][0]["checking_out"] is False
    assert cancelled["prompt"] == ""
    assert [e["type"] for e in rpc.received()] == ["cart.changed"]

    # Remove one item, then check TTL pruning and store clearing in a dedicated test.
    removed = rpc.call("cart.remove", {"item_id": hoka_item_id})
    assert [g["store_domain"] for g in removed["groups"]] == ["fellowproducts.com"]
    rpc.received()


def test_cart_ws_ttl_expiry_and_clear(rpc: Rpc, clock: MovableClock) -> None:
    session_id = rpc.call("session.create")["session_id"]
    rpc.call(
        "cart.add",
        {
            "session_id": session_id,
            "store_name": "Fellow",
            "store_domain": "fellowproducts.com",
            "product_name": "Stagg EKG Pro Kettle",
            "variant_label": "Matte Black",
            "product_url": "https://fellowproducts.com/products/stagg-ekg-pro",
            "unit_price_minor": 19500,
        },
    )
    rpc.received()

    clock.now += timedelta(days=14, seconds=1)
    expired = rpc.call("cart.list", {"session_id": session_id})
    assert expired["total_count"] == 0
    assert expired["groups"] == []

    # Add and clear cart cleanly.
    rpc.call(
        "cart.add",
        {
            "session_id": session_id,
            "store_name": "Northwind",
            "store_domain": "northwind.example",
            "product_name": "Pour-Over Dripper",
            "product_url": "https://northwind.example/p/dripper",
            "unit_price_minor": 3200,
        },
    )
    rpc.received()
    cleared = rpc.call(
        "cart.clear", {"session_id": session_id, "store_domain": "northwind.example"}
    )
    assert cleared["groups"] == []
    assert [e["type"] for e in rpc.received()] == ["cart.changed"]


def test_cart_ws_refuses_invalid_image_missing_session_and_missing_item(rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]

    with pytest.raises(RpcError) as bad_session:
        rpc.call(
            "cart.add",
            {
                "session_id": "missing-session",
                "store_name": "Fellow",
                "store_domain": "fellowproducts.com",
                "product_name": "Stagg EKG",
                "product_url": "https://fellowproducts.com/products/stagg-ekg",
                "unit_price_minor": 19500,
            },
        )
    assert bad_session.value.code == RpcErrorCode.SESSION_NOT_FOUND

    with pytest.raises(RpcError) as bad_img:
        rpc.call(
            "cart.add",
            {
                "session_id": session_id,
                "store_name": "Fellow",
                "store_domain": "fellowproducts.com",
                "product_name": "Stagg EKG",
                "product_url": "https://fellowproducts.com/products/stagg-ekg",
                "unit_price_minor": 19500,
                "image_data_url": "https://fellowproducts.com/image.png",
            },
        )
    assert bad_img.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as missing_item:
        rpc.call("cart.remove", {"item_id": "crt_missing"})
    assert missing_item.value.code == RpcErrorCode.INVALID_PARAMS


def test_commerce_ws_deliveries_watches_and_monthly_savings(rpc: Rpc, clock: MovableClock) -> None:
    initial = rpc.call("commerce.list", {})
    assert initial == {
        "deliveries": [],
        "watches": [],
        "monthly_savings_minor": 0,
        "monthly_savings_display": "$0.00",
    }

    req_id = rpc.send(
        "commerce.delivery_upsert",
        {
            "merchant": "Breville",
            "order_number": "BRV-404",
            "item_summary": "Bambino Plus Espresso Machine",
            "carrier": "UPS",
            "tracking_url": "https://www.ups.com/track?tracknum=1Z999",
            "stage": "ordered",
            "status_headline": "Order placed",
            "latest_scan": "Los Angeles, CA · 9:00 AM",
        },
    )
    assert "commerce.changed" not in rpc.before_answer(req_id)
    assert [e["type"] for e in rpc.received()] == ["commerce.changed"]
    listed_first = rpc.call("commerce.list", {})
    assert len(listed_first["deliveries"]) == 1
    assert listed_first["deliveries"][0]["superseded_count"] == 0
    assert listed_first["deliveries"][0]["previous_updates"] == []

    second = rpc.call(
        "commerce.delivery_upsert",
        {
            "merchant": "Breville",
            "order_number": "BRV-404",
            "item_summary": "Bambino Plus Espresso Machine",
            "carrier": "UPS",
            "tracking_url": "https://www.ups.com/track?tracknum=1Z999",
            "stage": "out_for_delivery",
            "status_headline": "Out for delivery",
            "arrival_text": "Today by 7 PM",
            "latest_scan": "San Francisco, CA · 7:15 AM",
        },
    )
    assert second["folded_previous"] is True
    assert second["delivery"]["superseded_count"] == 1
    assert second["delivery"]["previous_updates"] == [
        "ordered · Order placed (Los Angeles, CA · 9:00 AM)"
    ]
    assert [e["type"] for e in rpc.received()] == ["commerce.changed"]

    watch = rpc.call(
        "commerce.watch_create",
        {
            "kind": "price_drop",
            "title": "Fellow Ode Gen 2",
            "merchant": "Fellow",
            "product_url": "https://fellowproducts.com/products/ode",
            "target_price_minor": 29500,
            "current_price_minor": 34500,
            "currency": "USD",
        },
    )
    assert watch["status"] == "active"
    assert watch["target_display"] == "$295.00"
    assert [e["type"] for e in rpc.received()] == ["commerce.changed"]

    toggled = rpc.call("commerce.watch_toggle", {"watch_id": watch["id"], "active": False})
    assert toggled["watch"]["status"] == "paused"
    assert [e["type"] for e in rpc.received()] == ["commerce.changed"]

    with closing(connect()) as db:
        commerce_tracking.record_spend_event(
            db,
            SpendEventInput(
                kind="promo_code",
                merchant="Fellow",
                item="FELLOW50",
                amount_minor=5000,
                currency="USD",
            ),
            now=clock.now.timestamp(),
        )

    listed = rpc.call("commerce.list", {})
    assert len(listed["deliveries"]) == 1
    assert len(listed["watches"]) == 1
    assert listed["monthly_savings_minor"] == 5000
    assert listed["monthly_savings_display"] == "$50.00"

    deleted = rpc.call("commerce.watch_delete", {"watch_id": watch["id"]})
    assert deleted == {"deleted": watch["id"]}
    assert [e["type"] for e in rpc.received()] == ["commerce.changed"]

    with pytest.raises(RpcError) as missing_watch:
        rpc.call("commerce.watch_toggle", {"watch_id": watch["id"], "active": True})
    assert missing_watch.value.code == RpcErrorCode.INVALID_PARAMS
