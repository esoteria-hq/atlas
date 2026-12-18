"""Store tests for 14-day persistent store-grouped shopping cart and image data URL guards."""

import base64
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import sessions, shopping_cart
from atlas.store.db import connect
from atlas.store.shopping_cart import CART_TTL_SECONDS, CartItemInput, NoSuchCartItem

NOW = 1_800_000_000.0
PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        sessions.create_session(connection, "sess-1", source="chat", model="", now=NOW)
        sessions.create_session(connection, "sess-2", source="chat", model="", now=NOW)
        yield connection


def test_add_item_merges_same_variant_refreshes_ttl_and_groups_by_store(
    database: sqlite3.Connection,
) -> None:
    first = shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Fellow",
            store_domain="FellowProducts.com",
            product_name="Stagg EKG Pro Kettle",
            variant_label="Matte Black",
            product_url="https://fellowproducts.com/products/stagg-ekg-pro",
            unit_price_minor=19500,
            original_price_minor=22500,
            currency="USD",
            quantity=1,
            image_data_url=PNG_1X1,
        ),
        now=NOW,
    )
    assert first.quantity == 1
    assert first.price_display == "$195.00"
    assert first.savings_display == "$30.00"
    assert first.line_total_display == "$195.00"
    assert first.days_remaining == 14
    assert first.expires_at == NOW + CART_TTL_SECONDS

    # Adding the exact same session + URL + variant 5 days later merges and refreshes 14d TTL.
    later = NOW + 5 * 86400
    merged = shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Fellow",
            store_domain="fellowproducts.com",
            product_name="Stagg EKG Pro Kettle",
            variant_label="Matte Black",
            product_url="https://fellowproducts.com/products/stagg-ekg-pro",
            unit_price_minor=18900,
            original_price_minor=22500,
            currency="USD",
            quantity=2,
        ),
        now=later,
    )
    assert merged.id == first.id
    assert merged.quantity == 3
    assert merged.unit_price_minor == 18900
    assert merged.image_data_url == PNG_1X1
    assert merged.expires_at == later + CART_TTL_SECONDS

    # Different variant or different store creates separate items/groups.
    shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Northwind",
            store_domain="northwind.example",
            product_name="Ceramic Pour-Over Dripper",
            variant_label="Chalk White",
            product_url="https://northwind.example/p/dripper",
            unit_price_minor=3200,
            currency="EUR",
            quantity=1,
        ),
        now=later,
    )

    cart = shopping_cart.list_cart(database, "sess-1", now=later)
    assert cart.total_count == 4
    assert len(cart.groups) == 2

    fellow_group, nw_group = cart.groups
    assert fellow_group.store_domain == "fellowproducts.com"
    assert fellow_group.item_count == 3
    assert fellow_group.subtotal_minor == 56700
    assert fellow_group.subtotal_display == "$567.00"
    assert fellow_group.items[0].savings_display == "$108.00"
    assert fellow_group.items[0].days_remaining == 14

    assert nw_group.store_domain == "northwind.example"
    assert nw_group.subtotal_display == "€32.00"


def test_list_cart_prunes_items_past_14_day_ttl_and_computes_days_remaining(
    database: sqlite3.Connection,
) -> None:
    shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Hoka",
            store_domain="hoka.com",
            product_name="Clifton 9",
            product_url="https://www.hoka.com/en/us/clifton-9",
            unit_price_minor=14500,
        ),
        now=NOW,
    )

    mid = shopping_cart.list_cart(database, "sess-1", now=NOW + 10 * 86400 + 1)
    assert mid.total_count == 1
    assert mid.groups[0].items[0].days_remaining == 4

    expired = shopping_cart.list_cart(database, "sess-1", now=NOW + CART_TTL_SECONDS)
    assert expired.total_count == 0
    assert expired.groups == []
    (remaining_rows,) = database.execute("SELECT COUNT(*) FROM shopping_cart_items").fetchone()
    assert remaining_rows == 0


def test_update_remove_clear_and_checkout_state_lifecycle(
    database: sqlite3.Connection,
) -> None:
    kettle = shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Fellow",
            store_domain="fellowproducts.com",
            product_name="Stagg EKG",
            product_url="https://fellowproducts.com/products/stagg-ekg",
            unit_price_minor=19500,
            quantity=1,
        ),
        now=NOW,
    )
    grinder = shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Fellow",
            store_domain="fellowproducts.com",
            product_name="Ode Gen 2",
            product_url="https://fellowproducts.com/products/ode",
            unit_price_minor=34500,
            quantity=1,
        ),
        now=NOW,
    )
    shoes = shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-1",
            store_name="Hoka",
            store_domain="hoka.com",
            product_name="Bondi 8",
            product_url="https://www.hoka.com/en/us/bondi-8",
            unit_price_minor=16500,
            quantity=1,
        ),
        now=NOW,
    )

    updated = shopping_cart.update_quantity(database, kettle.id, 3, now=NOW + 10)
    assert updated.total_count == 5

    # Quantity 0 deletes the item cleanly.
    zeroed = shopping_cart.update_quantity(database, grinder.id, 0, now=NOW + 20)
    assert zeroed.total_count == 4
    assert [item.id for item in zeroed.groups[0].items] == [kettle.id]

    # Set checkout state on Fellow group only, then cancel, then mark ordered.
    checking = shopping_cart.set_checkout_state(
        database, "sess-1", "fellowproducts.com", state="checking_out", now=NOW + 30
    )
    assert checking.groups[0].checking_out is True
    assert checking.groups[1].checking_out is False

    cancelled = shopping_cart.set_checkout_state(
        database, "sess-1", "fellowproducts.com", state="active", now=NOW + 40
    )
    assert cancelled.groups[0].checking_out is False

    ordered = shopping_cart.set_checkout_state(
        database, "sess-1", "fellowproducts.com", state="ordered", now=NOW + 50
    )
    assert [g.store_domain for g in ordered.groups] == ["hoka.com"]

    # Remove single item and clear cart.
    removed = shopping_cart.remove_item(database, shoes.id, now=NOW + 60)
    assert removed.total_count == 0
    with pytest.raises(NoSuchCartItem):
        shopping_cart.remove_item(database, shoes.id, now=NOW + 70)


def test_clear_cart_single_store_and_full_session(database: sqlite3.Connection) -> None:
    # Clear single store leaves other stores intact.
    shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-2",
            store_name="Fellow",
            store_domain="fellowproducts.com",
            product_name="Carter Mug",
            product_url="https://fellowproducts.com/products/carter",
            unit_price_minor=3000,
        ),
        now=NOW,
    )
    shopping_cart.add_item(
        database,
        CartItemInput(
            session_id="sess-2",
            store_name="Breville",
            store_domain="breville.com",
            product_name="Knock Box",
            product_url="https://www.breville.com/us/en/knock-box",
            unit_price_minor=2995,
        ),
        now=NOW,
    )
    after_store_clear = shopping_cart.clear_cart(
        database, "sess-2", store_domain="fellowproducts.com", now=NOW + 10
    )
    assert [g.store_domain for g in after_store_clear.groups] == ["breville.com"]
    after_all_clear = shopping_cart.clear_cart(database, "sess-2", now=NOW + 20)
    assert after_all_clear.groups == []


@pytest.mark.parametrize(
    "bad_image",
    [
        "https://northwind.example/kettle.png",
        "http://northwind.example/kettle.jpg",
        "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
        "data:image/gif;base64,R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==",
        "data:image/png;base64,not-valid-base64!",
        "data:image/png;base64,",
        f"data:image/png;base64,{base64.b64encode(b'x' * (200 * 1024 + 1)).decode()}",
    ],
)
def test_add_item_refuses_remote_svg_or_oversized_image_data_urls(
    database: sqlite3.Connection, bad_image: str
) -> None:
    with pytest.raises(ValueError):
        shopping_cart.add_item(
            database,
            CartItemInput(
                session_id="sess-1",
                store_name="Fellow",
                store_domain="fellowproducts.com",
                product_name="Stagg EKG",
                product_url="https://fellowproducts.com/products/stagg-ekg",
                unit_price_minor=19500,
                image_data_url=bad_image,
            ),
            now=NOW,
        )
