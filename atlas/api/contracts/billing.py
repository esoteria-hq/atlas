"""The Account's billing as the gateway answers it for Settings' Billing tab, not the engine: `GET
/account/billing`; `POST /account/billing/cancel` and `/keep`, which cancel the Plan at the end of
its paid period or undo that; `POST /account/billing/card/start` and `/card`, the card changed in
Stripe's box on Atlas's page; and `POST /account/billing/stripe`, which opens Stripe's customer
portal at one step. The gateway may not import `atlas.api`, so it answers plain JSON these models
check (`tests/gateway/test_billing.py`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type BillingStep = Literal["card", "invoices", "cancel", "renew"]
# Why the rep cancelled, in Stripe's own cancellation feedback words.
type BillingCancelReason = Literal[
    "too_expensive",
    "unused",
    "missing_features",
    "switched_service",
    "too_complex",
    "low_quality",
    "customer_service",
    "other",
]


class BillingCard(BaseModel):
    """`brand` as Stripe names it ("visa", "mastercard"); `last4` its last four digits."""

    model_config = ConfigDict(extra="forbid")
    brand: str
    last4: str


class BillingInvoice(BaseModel):
    """`id`: Stripe's; `at`: when Stripe made it (Unix seconds); `amount`: "$259.00"; `paid`:
    false for one sent and still owed; `url`: Stripe's page for it."""

    model_config = ConfigDict(extra="forbid")
    id: str
    at: float
    amount: str
    paid: bool
    url: str | None


class BillingView(BaseModel):
    """`card` and `invoices` as Stripe holds them, the newest invoices first; `can_manage`: the
    Plan was paid through Stripe, so its customer portal opens (false for a Free plan, and with no
    Plan); `answered`: false when Stripe couldn't be read just now (the card and invoices then
    empty); `card_box`: the card is changed in Stripe's box on Atlas's own page, not on Stripe's
    card page (a publishable key is set on this server)."""

    model_config = ConfigDict(extra="forbid")
    card: BillingCard | None
    invoices: list[BillingInvoice]
    can_manage: bool
    answered: bool
    card_box: bool


class BillingStripeAsk(BaseModel):
    """`POST /account/billing/stripe`'s body: which step of Stripe's portal to open (its home for
    "invoices" and "renew")."""

    model_config = ConfigDict(extra="forbid")
    to: BillingStep


class BillingStripeOpened(BaseModel):
    """Where Stripe's portal is, one use, coming back to the website's Billing tab."""

    model_config = ConfigDict(extra="forbid")
    url: str


class BillingCancelAsk(BaseModel):
    """`POST /account/billing/cancel`'s body: the rep's reason, when they gave one."""

    model_config = ConfigDict(extra="forbid")
    reason: BillingCancelReason | None = None


class BillingRenewing(BaseModel):
    """What `POST /account/billing/cancel` and `/keep` leave: whether Stripe charges the Plan again
    at `until` (Unix seconds, the end of the period paid for)."""

    model_config = ConfigDict(extra="forbid")
    renews: bool
    until: float | None


class BillingCardStarted(BaseModel):
    """`POST /account/billing/card/start`'s answer: what Stripe's card box is opened with."""

    model_config = ConfigDict(extra="forbid")
    client_secret: str
    publishable_key: str


class BillingCardAsk(BaseModel):
    """`POST /account/billing/card`'s body: the SetupIntent Stripe's card box finished."""

    model_config = ConfigDict(extra="forbid")
    setup_intent: str


class BillingCardSaved(BaseModel):
    """The card the Plan is now charged to."""

    model_config = ConfigDict(extra="forbid")
    card: BillingCard
