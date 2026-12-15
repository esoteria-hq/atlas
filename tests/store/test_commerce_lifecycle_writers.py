"""Hypothesis stateful writer suites for COMMERCE_WATCHES and SHOPPING_CART_ITEMS."""

from __future__ import annotations

from collections import Counter
from contextlib import suppress
from typing import ClassVar

from hypothesis import strategies as st
from hypothesis.stateful import initialize

from atlas.store import commerce_tracking, shopping_cart
from atlas.store.commerce_tracking import WatchInput, WatchObservation
from atlas.store.money_lifecycles import COMMERCE_WATCHES, SHOPPING_CART_ITEMS
from atlas.store.shopping_cart import CartItemInput, NoSuchCartItem
from tests.store.test_lifecycle_writers import Writers, in_random_order, moves_to, writer


class CommerceWatchWriters(Writers):
    """Drives COMMERCE_WATCHES through create, toggle, evaluate, and list-expiry."""

    lifecycle = COMMERCE_WATCHES
    ended = ("expired",)
    moves = {
        "create_watch": frozenset(),
        "toggle_watch": moves_to(
            ("active", "paused", "paused_over_ceiling", "triggered", "completed"),
            "active",
            "paused",
            "expired",
        ),
        "evaluate_watch": (
            moves_to(("active",), "paused_over_ceiling", "triggered", "expired")
            | moves_to(("paused", "paused_over_ceiling", "triggered", "completed"), "expired")
        ),
        "list_expire": moves_to(("active",), "expired"),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.seq = 0

    @initialize()
    def seed_watch(self) -> None:
        self.create_watch()

    @writer()
    def create_watch(self) -> None:
        if len(self.ids) >= 3:
            return
        self.now += 1.0
        self.seq += 1
        created = commerce_tracking.create_watch(
            self.database,
            WatchInput(
                session_id=self.session,
                kind="buy_then",
                title=f"Item {self.seq}",
                merchant="Acme",
                product_url=f"https://acme.example/item/{self.seq}",
                target_price_minor=10_000,
                current_price_minor=12_000,
                ceiling_price_minor=15_000,
                seller_lock="Acme",
                expires_at=self.now + 60.0,
            ),
            now=self.now,
        )
        self.ids.append(created.id)

    @writer(pick=st.integers(min_value=0, max_value=9), active=st.booleans())
    def toggle_watch(self, pick: int, active: bool) -> None:
        if not self.ids:
            return
        self.now += 1.0
        with suppress(ValueError):
            commerce_tracking.toggle_watch(
                self.database,
                self.ids[pick % len(self.ids)],
                active=active,
                now=self.now,
            )

    @writer(
        pick=st.integers(min_value=0, max_value=9),
        price=st.sampled_from((9_000, 11_000, 18_000)),
        in_stock=st.booleans(),
        seller=st.sampled_from(("Acme", "Other")),
    )
    def evaluate_watch(self, pick: int, price: int, in_stock: bool, seller: str) -> None:
        if not self.ids:
            return
        self.now += 1.0
        commerce_tracking.evaluate_buy_then_watch(
            self.database,
            self.ids[pick % len(self.ids)],
            WatchObservation(price_minor=price, seller=seller, in_stock=in_stock),
            now=self.now,
        )

    @writer()
    def list_expire(self) -> None:
        self.now += 1.0
        commerce_tracking.list_state(self.database, session_id=self.session, now=self.now)


class ShoppingCartItemWriters(Writers):
    """Drives SHOPPING_CART_ITEMS through add, quantity, checkout state moves, and remove."""

    lifecycle = SHOPPING_CART_ITEMS
    ended = ("ordered", "removed")
    moves = {
        "add_item": frozenset(),
        "start_checkout": moves_to(("active",), "checking_out"),
        "cancel_checkout": moves_to(("checking_out",), "active"),
        "finish_checkout": moves_to(("active", "checking_out"), "ordered"),
        "update_qty": frozenset(),
        "remove_item": frozenset(),
    }
    promises = ("declared", "own moves", "ended stays ended")
    checked: ClassVar[Counter[str]]

    def __init__(self) -> None:
        super().__init__()
        self.seq = 0

    @initialize()
    def seed_item(self) -> None:
        self.add_item()

    @writer()
    def add_item(self) -> None:
        if len(self.ids) >= 3:
            return
        self.now += 1.0
        self.seq += 1
        created = shopping_cart.add_item(
            self.database,
            CartItemInput(
                session_id=self.session,
                store_name="Acme",
                store_domain="acme.example",
                product_name=f"Widget {self.seq}",
                product_url=f"https://acme.example/w/{self.seq}",
                unit_price_minor=2_500,
            ),
            now=self.now,
        )
        if created.id not in self.ids:
            self.ids.append(created.id)

    @writer()
    def start_checkout(self) -> None:
        self.now += 1.0
        with suppress(NoSuchCartItem):
            shopping_cart.set_checkout_state(
                self.database,
                self.session,
                "acme.example",
                state="checking_out",
                now=self.now,
            )

    @writer()
    def cancel_checkout(self) -> None:
        self.now += 1.0
        shopping_cart.set_checkout_state(
            self.database,
            self.session,
            "acme.example",
            state="active",
            now=self.now,
        )

    @writer()
    def finish_checkout(self) -> None:
        self.now += 1.0
        shopping_cart.set_checkout_state(
            self.database,
            self.session,
            "acme.example",
            state="ordered",
            now=self.now,
        )

    @writer(pick=st.integers(min_value=0, max_value=9), qty=st.integers(min_value=0, max_value=3))
    def update_qty(self, pick: int, qty: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        with suppress(NoSuchCartItem):
            shopping_cart.update_quantity(
                self.database,
                self.ids[pick % len(self.ids)],
                qty,
                now=self.now,
            )

    @writer(pick=st.integers(min_value=0, max_value=9))
    def remove_item(self, pick: int) -> None:
        if not self.ids:
            return
        self.now += 1.0
        with suppress(NoSuchCartItem):
            shopping_cart.remove_item(
                self.database,
                self.ids[pick % len(self.ids)],
                now=self.now,
            )


def test_commerce_watches_stay_declared() -> None:
    in_random_order(CommerceWatchWriters)


def test_shopping_cart_items_stay_declared() -> None:
    in_random_order(ShoppingCartItemWriters)
