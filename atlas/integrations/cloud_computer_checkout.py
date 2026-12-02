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
