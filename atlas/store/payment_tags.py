"""Which cards pay, and the tag a payment carries (GLOSSARY, Card category): paying adds no money,
so a payment is never Grow; it is Save only when paying avoids a loss the evidence states (a late
fee, a paid service lapsing, an early-payment discount), its figure that loss and never what the
payment pays; otherwise it is an Answer. A card pays when its money goes out (a purchase, a credit
spend, a Sales quote's Pay and start), when it presses a website's Pay (not its Cancel), or when
an app call's effect check read it as spending. Money research is held to it as it submits
(`refusal`), and the card's tag to it as the card is shown (`tag`)."""

from decimal import Decimal
from typing import Any, Literal, cast

from atlas.card_kinds import CardKind, facts
from atlas.store.financial_models import Assessment
from atlas.store.site_buttons import number_of, site_amount, site_cancels, site_pays

type Category = Literal["grow", "save", "answer"]

# What money research is told when its finding on a payment breaks the rule, as its prompt says it.
RULE = (
    "A payment is never Grow: paying adds no money. It is Save only when paying avoids a loss the"
    " evidence states (a late fee, a paid service lapsing, an early-payment discount), with that"
    " loss as the amount, never what the payment pays; otherwise it is Answer."
)


def pays(kind: CardKind, payload: dict[str, Any]) -> bool:
    """Whether a card of `kind` showing `payload` pays out the user's money or credits."""
    if facts(kind).money_goes_out:
        return True
    match kind:
        case "browser.send":
            return site_pays(payload) and not site_cancels(payload)
        case "tool.action":
            context = payload.get("context")
            effect = (
                cast(dict[str, Any], context).get("effect") if isinstance(context, dict) else None
            )
            return isinstance(effect, dict) and cast(dict[str, Any], effect).get("kind") == "spend"
        case _:
            return False


def tag(category: Category, *, figure: bool) -> Category:
    """The tag a payment shows for `category`: Save beside its figure, else Answer."""
    return "save" if category == "save" and figure else "answer"


def refusal(kind: CardKind, payload: dict[str, Any], finding: Assessment) -> str | None:
    """Why money research's `finding` can't stand on a card of `kind` showing `payload`, for the
    research to answer again; None when it can: every card but a payment, and on a payment an
    Answer, or a Save whose amount isn't what the payment pays."""
    if not pays(kind, payload) or finding.category == "answer":
        return None
    if finding.category == "grow" or finding.amount is None:
        return RULE
    if finding.amount.net() == _paid(kind, payload):
        return f"{finding.amount.net()} is what the payment pays. {RULE}"
    return None


def _paid(kind: CardKind, payload: dict[str, Any]) -> Decimal | None:
    """The amount a payment pays, in its currency's whole units; None where its card names none."""
    match kind:
        case "finance.buy":
            amount = payload.get("amount")
            if not isinstance(amount, dict):
                return None
            return number_of(str(cast(dict[str, Any], amount).get("display")))
        case "browser.send":
            shown = site_amount(payload)
            return number_of(shown) if shown else None
        case _:
            return None
