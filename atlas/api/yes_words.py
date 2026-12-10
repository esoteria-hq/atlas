"""Each kind's yes word: what its yes does, named by the engine on the card.

See docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md."""

from collections.abc import Callable, Collection
from email.utils import parseaddr

from atlas.api.contracts.approval_bodies import (
    BrowserCardBody,
    CalendarCardBody,
    EmailCardBody,
    FinanceCardBody,
    OfferCardBody,
    PurchaseCardBody,
    QuoteCardBody,
    RuleCardBody,
    SkillCardBody,
    SlackCardBody,
    TextCardBody,
)
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.plain_headings import NameOf, name_in, people_words
from atlas.approvals.lesson_offers import YES as OFFER_YES
from atlas.approvals.rule_changes import YES as RULE_YES
from atlas.approvals.skill_suggestions import YES as SKILL_YES
from atlas.integrations import finance_catalogue
from atlas.store.calendar_yes_words import calendar_yes_word
from atlas.tools.action_cards import APPLY

SEND = "Send"
# The raw Google or Microsoft request: Atlas runs exactly that call.
RUN = "Run"

# One kind of card's yes word, from its fields.
type YesWord = Callable[[ApprovalCard], str]
# The words on one kind of card's yes key, naming who it reaches or what it pays; None where the
# yes word alone is the key. `own` is the user's own addresses, lowercase.
type YesKey = Callable[[ApprovalCard, NameOf, Collection[str]], str | None]
BUY = "Buy"


def says(word: str) -> YesWord:
    """A yes that is `word` whatever the card's fields."""
    return lambda _card: word


def browser_yes(card: ApprovalCard) -> str:
    return (card.body.browser.button or SEND) if isinstance(card.body, BrowserCardBody) else APPLY


def calendar_yes(card: ApprovalCard) -> str:
    if not isinstance(card.body, CalendarCardBody):
        return APPLY
    change = card.body.calendar
    return calendar_yes_word(change.action, change.response, bool(change.declines))


def finance_yes(card: ApprovalCard) -> str:
    return (
        finance_catalogue.YES.get(card.body.finance.action, APPLY)
        if isinstance(card.body, FinanceCardBody)
        else APPLY
    )


def rule_yes(card: ApprovalCard) -> str:
    return RULE_YES[card.body.rule.action] if isinstance(card.body, RuleCardBody) else APPLY


def skill_yes(card: ApprovalCard) -> str:
    return SKILL_YES[card.body.skill.action] if isinstance(card.body, SkillCardBody) else APPLY


def offer_yes(card: ApprovalCard) -> str:
    return OFFER_YES[card.body.offer.offer] if isinstance(card.body, OfferCardBody) else APPLY


def quote_yes(card: ApprovalCard) -> str:
    return (
        "Pay and renew"
        if isinstance(card.body, QuoteCardBody) and card.body.quote and card.body.quote.renewing
        else "Pay and start"
    )


def no_key(_card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    return None


def purchase_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A Ramp purchase's key says what it pays ("Buy $1,188.00", the design page's); a Link
    purchase is allowed in Link."""
    if not isinstance(card.body, PurchaseCardBody) or card.body.purchase.provider == "link":
        return None
    return f"{BUY} {card.body.purchase.amount.display}"


def _send_to(reached: list[str]) -> str | None:
    return f"{SEND} to {people_words(reached)}" if reached else None


def email_key(card: ApprovalCard, name_of: NameOf, own: Collection[str]) -> str | None:
    """Everyone the email reaches besides the user (`own`), its main recipient first."""
    if not isinstance(card.body, EmailCardBody):
        return None
    draft = card.body.email
    everyone = [*draft.to, *draft.cc, *draft.bcc]
    others = [each for each in everyone if parseaddr(each)[1].lower() not in own]
    return _send_to([_first_name(name_in(address, name_of)) for address in others])


def slack_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A message's person by first name, a group's people, or a channel by its name."""
    if not isinstance(card.body, SlackCardBody):
        return None
    where = card.body.slack.destination
    if where.kind == "dm":
        return _send_to([_first_name(where.label.removeprefix("DM with "))])
    if where.kind == "group_dm":
        return _send_to([_first_name(person) for person in where.label.split(", ")])
    return _send_to([where.label])


def text_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A text's person, a named group by its name, an unnamed one by its people."""
    if not isinstance(card.body, TextCardBody):
        return None
    draft = card.body.text_message
    unnamed = draft.group and draft.to == ", ".join(draft.people)
    return _send_to(draft.people if unnamed else [draft.to])


def _first_name(who: str) -> str:
    if "@" in who or who[:1] in "+#(" or who[:1].isdigit():
        return who
    return who.split(" ")[0]
