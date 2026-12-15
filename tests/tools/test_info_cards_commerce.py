"""Tests for rich commerce InfoCards, image data URL validation, and commerce agent tools."""

from __future__ import annotations

import asyncio
import base64
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.db import connect
from atlas.tools.info_cards import cards_shown, show_info_cards
from atlas.tools.registry import ToolContext, dispatch
from atlas.tools.step_words import step_words

PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
OVERSIZED_PNG = "data:image/png;base64," + base64.b64encode(b"x" * (200 * 1024 + 1)).decode("ascii")


def _run_tool(tool_name: str, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    outcome = asyncio.run(dispatch(tool_name, json.dumps(args), ctx, offered={tool_name}))
    return json.loads(outcome.output)


def test_show_info_cards_supports_rich_product_and_shipment_tracking_and_omits_when_none() -> None:
    payload = {
        "cards": [
            {
                "kind": "product",
                "name": "Stagg EKG Pro Kettle",
                "price": "$195.00",
                "seller": "Fellow",
                "url": "https://fellowproducts.com/products/stagg-ekg-pro",
                "rating": 4.8,
                "availability": "In stock",
                "rich": {
                    "store_domain": "fellowproducts.com",
                    "original_price": "$225.00",
                    "savings_label": "Save $30",
                    "badge": "Top pick",
                    "rating_count": 412,
                    "image_data_url": PNG_1X1,
                    "about": "Variable temperature gooseneck electric kettle.",
                    "review_summary": "Fast heat-up and steady pour flow.",
                    "in_stock": True,
                    "variants": [
                        {
                            "label": "Matte Black",
                            "color_hex": "#18181B",
                            "price": "$195.00",
                            "in_stock": True,
                            "url": "https://fellowproducts.com/products/stagg-ekg-pro",
                            "image_data_url": PNG_1X1,
                        }
                    ],
                    "offers": [
                        {
                            "seller": "Fellow",
                            "price": "$195.00",
                            "delivery": "Free 2-day shipping",
                            "url": "https://fellowproducts.com/products/stagg-ekg-pro",
                            "in_stock": True,
                            "note": "Direct warranty",
                        }
                    ],
                    "specs": [{"label": "Capacity", "value": "0.9 L"}],
                },
            },
            {
                "kind": "shipment",
                "item": "Bambino Plus Espresso Machine",
                "carrier": "UPS",
                "status": "Out for delivery",
                "url": "https://www.ups.com/track?tracknum=1Z999",
                "arrival": "Today by 7 PM",
                "tracking": {
                    "delivery_id": "del_123",
                    "stage": "out_for_delivery",
                    "order_number": "BRV-404",
                    "merchant": "Breville",
                    "latest_scan": "San Francisco, CA · 7:15 AM",
                    "previous_updates": ["shipped · Left Oakland hub (Oakland, CA · 2:10 AM)"],
                    "superseded_count": 1,
                },
            },
            {
                "kind": "product",
                "name": "Clifton 9",
                "price": "$145.00",
                "seller": "Hoka",
                "url": "https://www.hoka.com/en/us/clifton-9",
            },
        ]
    }
    with closing(connect()) as db:
        ctx = ToolContext("session-info", MemoryStore(), db)
        result = _run_tool("ShowInfoCards", payload, ctx)
    assert result["shown"] == 3

    wire_cards = cards_shown(payload)
    assert len(wire_cards) == 3
    assert wire_cards[0]["rich"]["variants"][0]["label"] == "Matte Black"
    assert wire_cards[1]["tracking"]["stage"] == "out_for_delivery"
    assert "rich" not in wire_cards[2]


def test_show_info_cards_refuses_remote_svg_and_oversized_image_data_urls() -> None:
    bad_images = [
        "http://fellowproducts.com/kettle.png",
        "https://fellowproducts.com/kettle.jpg",
        "data:image/svg+xml;base64,PHN2Zy8+",
        OVERSIZED_PNG,
    ]
    with closing(connect()) as db:
        ctx = ToolContext("session-info", MemoryStore(), db)
        for bad_img in bad_images:
            rich_bad = {
                "cards": [
                    {
                        "kind": "product",
                        "name": "Stagg EKG Pro",
                        "price": "$195.00",
                        "seller": "Fellow",
                        "url": "https://fellowproducts.com/products/stagg-ekg-pro",
                        "rich": {"image_data_url": bad_img},
                    }
                ]
            }
            outcome = json.loads(show_info_cards(rich_bad, ctx))
            assert "error" in outcome
            assert cards_shown(rich_bad) == []

            variant_bad = {
                "cards": [
                    {
                        "kind": "product",
                        "name": "Stagg EKG Pro",
                        "price": "$195.00",
                        "seller": "Fellow",
                        "url": "https://fellowproducts.com/products/stagg-ekg-pro",
                        "rich": {
                            "variants": [
                                {"label": "Matte White", "image_data_url": bad_img},
                            ]
                        },
                    }
                ]
            }
            variant_outcome = json.loads(show_info_cards(variant_bad, ctx))
            assert "error" in variant_outcome
            assert cards_shown(variant_bad) == []


def test_cart_tools_add_merge_view_expire_and_remove() -> None:
    base_time = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    now_ref = [base_time]

    with closing(connect()) as db:
        sessions.create_session(
            db, "session-cart", source="chat", model="test", now=base_time.timestamp()
        )
        ctx = ToolContext("session-cart", MemoryStore(), db, clock=lambda: now_ref[0])

        added_1 = _run_tool(
            "AddToCart",
            {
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
            ctx,
        )
        item_id = added_1["added_item_id"]
        assert added_1["cart"]["total_count"] == 1
        assert added_1["cart"]["groups"][0]["subtotal_display"] == "$195.00"

        # Matching product_url + variant_label merges cleanly.
        added_2 = _run_tool(
            "AddToCart",
            {
                "store_name": "Fellow",
                "store_domain": "fellowproducts.com",
                "product_name": "Stagg EKG Pro Kettle",
                "variant_label": "Matte Black",
                "product_url": "https://fellowproducts.com/products/stagg-ekg-pro",
                "unit_price_minor": 19500,
                "original_price_minor": 22500,
                "currency": "USD",
                "quantity": 2,
            },
            ctx,
        )
        assert added_2["added_item_id"] == item_id
        assert added_2["cart"]["total_count"] == 3

        # Remote http/https or oversized images are rejected cleanly.
        bad_add = _run_tool(
            "AddToCart",
            {
                "store_name": "Hoka",
                "store_domain": "hoka.com",
                "product_name": "Clifton 9",
                "product_url": "https://www.hoka.com/en/us/clifton-9",
                "unit_price_minor": 14500,
                "image_data_url": "https://hoka.com/clifton.png",
            },
            ctx,
        )
        assert "error" in bad_add

        viewed = _run_tool("ViewCart", {}, ctx)
        assert viewed["total_count"] == 3
        assert viewed["groups"][0]["items"][0]["days_remaining"] == 14
        assert viewed["groups"][0]["items"][0]["savings_display"] == "$90.00"
        assert viewed["groups"][0]["items"][0]["line_total_display"] == "$585.00"

        removed = _run_tool("RemoveFromCart", {"item_id": item_id}, ctx)
        assert removed["total_count"] == 0
        assert removed["groups"] == []

        # Verify 14-day TTL auto-prune via ViewCart.
        _run_tool(
            "AddToCart",
            {
                "store_name": "Northwind",
                "store_domain": "northwind.example",
                "product_name": "Pour-Over Dripper",
                "product_url": "https://northwind.example/dripper",
                "unit_price_minor": 3200,
            },
            ctx,
        )
        now_ref[0] = base_time + timedelta(days=14, seconds=1)
        expired_view = _run_tool("ViewCart", {}, ctx)
        assert expired_view["total_count"] == 0


def test_delivery_tracker_tool_folds_updates() -> None:
    now = datetime(2026, 12, 15, 11, 0, tzinfo=UTC)
    with closing(connect()) as db:
        ctx = ToolContext("session-comm", MemoryStore(), db, clock=lambda: now)

        first_del = _run_tool(
            "UpsertDeliveryTracker",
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
            ctx,
        )
        assert first_del["folded_previous"] is False
        assert first_del["delivery"]["superseded_count"] == 0

        second_del = _run_tool(
            "UpsertDeliveryTracker",
            {
                "merchant": "Breville",
                "order_number": "BRV-404",
                "item_summary": "Bambino Plus Espresso Machine",
                "carrier": "UPS",
                "tracking_url": "https://www.ups.com/track?tracknum=1Z999",
                "stage": "shipped",
                "status_headline": "In transit",
                "latest_scan": "Oakland, CA · 2:10 AM",
            },
            ctx,
        )
        assert second_del["folded_previous"] is True
        assert second_del["delivery"]["superseded_count"] == 1
        assert second_del["delivery"]["previous_updates"] == [
            "ordered · Order placed (Los Angeles, CA · 9:00 AM)"
        ]


def test_watch_and_saving_tools_enforce_ceiling_and_sum_monthly() -> None:
    now = datetime(2026, 12, 15, 11, 0, tzinfo=UTC)
    with closing(connect()) as db:
        ctx = ToolContext("session-comm", MemoryStore(), db, clock=lambda: now)

        bad_watch = _run_tool(
            "CreateCommerceWatch",
            {
                "kind": "buy_then",
                "title": "Fellow Ode Gen 2",
                "merchant": "Fellow",
                "product_url": "https://fellowproducts.com/products/ode",
                "ceiling_price_minor": 0,
            },
            ctx,
        )
        assert "error" in bad_watch

        watch = _run_tool(
            "CreateCommerceWatch",
            {
                "kind": "buy_then",
                "title": "Fellow Ode Gen 2",
                "merchant": "Fellow",
                "product_url": "https://fellowproducts.com/products/ode",
                "target_price_minor": 28000,
                "ceiling_price_minor": 29500,
                "seller_lock": "Fellow",
                "currency": "USD",
            },
            ctx,
        )
        assert watch["watch"]["status"] == "active"
        assert watch["watch"]["ceiling_price_minor"] == 29500

        saving_1 = _run_tool(
            "RecordCommerceSaving",
            {
                "kind": "promo_code",
                "merchant": "Fellow",
                "item": "FELLOW20 on kettle",
                "amount_minor": 2000,
                "currency": "USD",
            },
            ctx,
        )
        assert saving_1["monthly_savings_minor"] == 2000
        assert saving_1["monthly_savings_display"] == "$20.00"

        saving_2 = _run_tool(
            "RecordCommerceSaving",
            {
                "kind": "price_match",
                "merchant": "Breville",
                "item": "Price match refund",
                "amount_minor": 5000,
                "currency": "USD",
            },
            ctx,
        )
        assert saving_2["monthly_savings_minor"] == 7000
        assert saving_2["monthly_savings_display"] == "$70.00"

        for tool_name in (
            "AddToCart",
            "ViewCart",
            "RemoveFromCart",
            "UpsertDeliveryTracker",
            "CreateCommerceWatch",
            "RecordCommerceSaving",
        ):
            words = step_words(tool_name, {})
            assert words.doing != "Working on your ask"
