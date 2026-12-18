"""The lifecycles of money: a card's money check."""

from typing import Literal, Never

from atlas.store.lifecycle import Lifecycle

type FinancialCardState = Literal[
    "pending", "retry", "researching", "assessed", "ignored", "stopped", "blocked"
]

type FinancialCardGroup = Literal["due"]

# A card's money check is queued pending when the card is made or changes (the `financial_*`
# triggers on approvals, execution_cards, proactive_observations, task_authority and card_worth;
# `financial.prepared_question`). Only a correction's writer goes through `move`: the rest match
# the row by its research session (`session_id`) or several rows at once, or write their own
# `WHERE`.
FINANCIAL_CARDS = Lifecycle[FinancialCardState, FinancialCardGroup](
    table="financial_cards",
    column="state",
    key="card_key",
    moves={
        # Claimed for research (`financial.start`, fenced on the revision); set aside, an action
        # Home hasn't shown, or stopped with its work (`start`, blind); queued again by a change;
        # assessed by a correction of the outcome it shares (`financial_corrections`, through
        # `move` for each card of the outcome that holds an assessment).
        "pending": ("researching", "ignored", "stopped", "pending", "assessed"),
        "retry": ("researching", "ignored", "stopped", "pending", "assessed"),
        # Its findings recorded (`financial.submit`); failed, retried later or blocked after six
        # (`financial.fail`), or stopped with its work; queued again by a change, a profile that
        # changed under it (`check_profile`), a source that changed (`financial_evidence`) or
        # Forget everything (`financial_forget.forget_all`).
        "researching": ("assessed", "retry", "blocked", "stopped", "pending"),
        # Queued again by a change; a correction again.
        "assessed": ("pending", "assessed"),
        # Home showed the action (`financial.results_shown`); a correction, which counts as its
        # check, so showing it later researches nothing.
        "ignored": ("pending", "assessed"),
        # Never left: no change queues them again, and a correction gives them the figure without
        # moving them (`financial_corrections`).
        "stopped": (),
        "blocked": (),
    },
    groups={
        "due": ("pending", "retry"),
    },
    starts=("pending",),
    rests=("assessed", "ignored", "stopped", "blocked"),
    literals=("atlas.store.money_lifecycles.FinancialCardState",),
)

type CartItemStatus = Literal["active", "checking_out", "ordered", "removed"]

# A chat's persistent cart item (`shopping_cart.add_item`, `update_quantity`, `remove_item`);
# `shopping_cart.set_checkout_state` transitions whole store groups by `(session_id, store_domain)`.
SHOPPING_CART_ITEMS = Lifecycle[CartItemStatus, Never](
    table="shopping_cart_items",
    column="status",
    key="id",
    moves={
        "active": ("checking_out", "ordered", "removed"),
        "checking_out": ("active", "ordered", "removed"),
        "ordered": (),
        "removed": (),
    },
    groups={},
    starts=("active",),
    rests=("active", "ordered", "removed"),
    literals=(
        "atlas.api.contracts.commerce.CartItemStatus",
        "atlas.store.shopping_cart.CartItemStatus",
        "atlas.store.money_lifecycles.CartItemStatus",
    ),
)

type CommerceWatchStatus = Literal[
    "active", "paused", "paused_over_ceiling", "triggered", "completed", "expired"
]

# Background commerce watch (`commerce_tracking.create_watch`, `toggle_watch`,
# `evaluate_buy_then_watch`).
COMMERCE_WATCHES = Lifecycle[CommerceWatchStatus, Never](
    table="commerce_watches",
    column="status",
    key="id",
    moves={
        "active": ("active", "paused", "paused_over_ceiling", "triggered", "completed", "expired"),
        "paused": ("active", "paused", "expired"),
        "paused_over_ceiling": ("active", "paused", "expired"),
        "triggered": ("active", "paused", "completed", "expired"),
        "completed": ("active", "paused", "expired"),
        "expired": (),
    },
    groups={},
    starts=("active", "paused"),
    rests=("active", "paused", "paused_over_ceiling", "triggered", "completed", "expired"),
    literals=(
        "atlas.api.contracts.commerce.CommerceWatchStatus",
        "atlas.store.commerce_tracking.CommerceWatchStatus",
        "atlas.store.money_lifecycles.CommerceWatchStatus",
    ),
)
