"""A one-time card on its way to a checkout on the cloud computer, and how paying there went.

The card is held in memory only
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md): its
text shows only its last four digits, it has no JSON, pickled or copied form, and
`OneTimeCard.fill_and_pay_body` is its one way out: the body of the cloud computer's
fill-and-pay request (`FillAndPayRequest` in `cloud_computer/cloud_computer/contracts.py`).
"""

from dataclasses import asdict, dataclass
from typing import Any, Literal, NoReturn, cast

from atlas.integrations.cloud_computer_types import Page, page_from_response

type HandedBackCause = Literal[
    "checkout_total",
    "checkout_address",
    "checkout_item",
    "store",
    "card_details",
    "setting_changed",
    "other",
]

HANDED_BACK_EXPLANATIONS: dict[HandedBackCause, str] = {
    "checkout_total": "couldn't confirm the total on the checkout page",
    "checkout_address": "couldn't confirm the shipping address on the checkout page",
    "checkout_item": "couldn't confirm the item's price on the checkout page",
    "store": "the checkout page wasn't this order's store",
    "card_details": "couldn't enter your saved card on the checkout page",
    "setting_changed": "couldn't confirm auto-approve still applies here",
    "other": "the checkout didn't go through on it",
}

_CARD_DETAIL_TERMS = (
    "card field",
    "payment field",
    "card number",
    "saved card",
    "billing",
    "cvc",
    "cvv",
    "expiry",
    "expiration",
    "iframe",
    "frame",
)
_ADDRESS_TERMS = ("shipping address", "delivery address", "ship to", "deliver to")
_ITEM_TERMS = ("item price", "item's price", "unit price", "line item")
_STORE_TERMS = (
    "different store",
    "other store",
    "wrong store",
    "wrong site",
    "store domain",
    "merchant domain",
    "not this order's store",
)
_TOTAL_TERMS = ("checkout total", "order total", "total changed", "currency changed")
_SETTING_TERMS = ("auto-approve", "auto approve", "setting changed", "authority", "permission")


def handed_back_explanation(cause: HandedBackCause) -> str:
    """Plain user-facing explanation text for a checkout hand-back cause."""
    return HANDED_BACK_EXPLANATIONS[cause]


def handed_back_message(cause: HandedBackCause, detail: str = "") -> str:
    """User-facing hand-back sentence carrying the exact plain explanation for `cause`."""
    explanation = handed_back_explanation(cause)
    cleaned = detail.strip()
    if not cleaned:
        return f"Handed back to you: {explanation}."
    if explanation in cleaned:
        return cleaned
    ended = cleaned if cleaned.endswith((".", "?")) else f"{cleaned}."
    return f"{ended} Handed back to you: {explanation}."


_CAUSE_RULES: tuple[tuple[HandedBackCause, tuple[str, ...]], ...] = (
    ("card_details", _CARD_DETAIL_TERMS),
    ("checkout_address", _ADDRESS_TERMS),
    ("checkout_item", _ITEM_TERMS),
    ("store", _STORE_TERMS),
    ("checkout_total", _TOTAL_TERMS),
    ("setting_changed", _SETTING_TERMS),
)


def classify_take_over_cause(detail: str) -> HandedBackCause:
    """Map a checkout take-over or cloud computer error detail to a structured `HandedBackCause`."""
    lowered = detail.casefold()
    for cause, terms in _CAUSE_RULES:
        if any(term in lowered for term in terms):
            return cause
    return "other"


@dataclass(frozen=True)
class BillingAddress:
    line1: str
    city: str
    postal_code: str
    country: str
    line2: str = ""
    region: str = ""


class OneTimeCard:
    """A single-use card's details, as Link or Ramp handed them to the engine."""

    __slots__ = ("_cvc", "_number", "billing_address", "expiry_month", "expiry_year", "name")

    def __init__(
        self,
        *,
        number: str,
        expiry_month: int,
        expiry_year: int,
        cvc: str,
        name: str = "",
        billing_address: BillingAddress | None = None,
    ) -> None:
        self._number, self._cvc = number, cvc
        self.expiry_month, self.expiry_year = expiry_month, expiry_year
        self.name, self.billing_address = name, billing_address

    @property
    def last4(self) -> str:
        return self._number[-4:]

    def __repr__(self) -> str:
        return f"OneTimeCard(ending {self.last4})"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce_ex__(self, protocol: object) -> NoReturn:
        raise TypeError("A one-time card is never stored or copied.")

    def fill_and_pay_body(self, pay_button: int, evidence: str) -> dict[str, Any]:
        """The fill-and-pay request's body: this card, and the recorded checkout it pays at."""
        return {
            "ref": pay_button,
            "expected_evidence": evidence,
            "card": {
                "number": self._number,
                "expiry_month": self.expiry_month,
                "expiry_year": self.expiry_year,
                "cvc": self._cvc,
                "name": self.name,
                "billing_address": asdict(self.billing_address) if self.billing_address else None,
            },
        }


type CheckoutOutcome = Literal["confirmed", "declined", "unknown", "take_over"]


@dataclass(frozen=True)
class CheckoutResult:
    """How paying went: confirmed (the site said so), declined (`detail` is the site's words),
    unknown (Atlas clicked pay, but the site didn't say), or take_over (nothing was typed or
    clicked). `page` and `picture` (a JPEG, base64) show the checkout afterwards, when the cloud
    computer could read it."""

    outcome: CheckoutOutcome
    detail: str
    page: Page | None = None
    picture: str | None = None

    @property
    def handed_back_cause(self) -> HandedBackCause | None:
        """Structured cause when the cloud computer handed checkout back (`take_over`)."""
        if self.outcome != "take_over":
            return None
        return classify_take_over_cause(self.detail)


def checkout_result(answer: dict[str, Any]) -> CheckoutResult:
    outcome = answer.get("outcome")
    if outcome not in ("confirmed", "declined", "unknown", "take_over"):
        raise ValueError(f"The cloud computer answered {outcome!r}.")
    page, picture = answer.get("page"), answer.get("picture")
    return CheckoutResult(
        outcome=outcome,
        detail=str(answer.get("detail", "")),
        page=page_from_response(cast(dict[str, Any], page)) if isinstance(page, dict) else None,
        picture=picture if isinstance(picture, str) else None,
    )
