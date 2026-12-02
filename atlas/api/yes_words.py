"""Each kind's yes word: what its yes does, named by the engine on the card so the main window's
key, Compose's key, the spoken hint and the countdown say the same word
(.scratch/card-system/spec.md, decision 20); `kind_views` gives each kind its word and key
(`kind_views.yes_word`, `yes_key`). A tool's write says the word its tool declares
(`tools.action_cards`). A send's key, and only its key, also names who it reaches ("Send to
Sam"), so it can't be mistaken for a question card's Answer, and a Ramp purchase's what it pays;
what is said to approve it stays the yes word
(docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md)."""

from collections.abc import Callable, Collection
from email.utils import parseaddr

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
    # A website's button, by its words.
    return (card.browser.button or SEND) if card.browser is not None else APPLY


def calendar_yes(card: ApprovalCard) -> str:
    change = card.calendar
    if change is None:
        return APPLY
    return calendar_yes_word(change.action, change.response, bool(change.declines))


def finance_yes(card: ApprovalCard) -> str:
    return finance_catalogue.YES.get(card.finance.action, APPLY) if card.finance else APPLY


def rule_yes(card: ApprovalCard) -> str:
    return RULE_YES[card.rule.action] if card.rule is not None else APPLY


def skill_yes(card: ApprovalCard) -> str:
    return SKILL_YES[card.skill.action] if card.skill is not None else APPLY


def offer_yes(card: ApprovalCard) -> str:
    return OFFER_YES[card.offer.offer] if card.offer is not None else APPLY


def quote_yes(card: ApprovalCard) -> str:
    # A Sales quote pays from the Atlas balance and starts the work, or renews the user's Atlas
    # mailboxes.
    return "Pay and renew" if card.quote and card.quote.renewing else "Pay and start"


def no_key(_card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    return None


def purchase_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A Ramp purchase's key says what it pays ("Buy $1,188.00", the design page's); a Link
    purchase is allowed in Link."""
    if card.purchase is None or card.purchase.provider == "link":
        return None
    return f"{BUY} {card.purchase.amount.display}"


def _send_to(reached: list[str]) -> str | None:
    """A send's key naming who it reaches by first name ("Send to Sam", "Send to Sam and 2
    others", "Send to #deals"); None when it names nobody yet."""
    return f"{SEND} to {people_words(reached)}" if reached else None


def email_key(card: ApprovalCard, name_of: NameOf, own: Collection[str]) -> str | None:
    """Everyone the email reaches besides the user (`own`), its main recipient first."""
    if not card.email:
        return None
    draft = card.email
    everyone = [*draft.to, *draft.cc, *draft.bcc]
    others = [each for each in everyone if parseaddr(each)[1].lower() not in own]
    return _send_to([_first_name(name_in(address, name_of)) for address in others])


def slack_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A message's person by first name, a group's people, or a channel by its name."""
    if not card.slack:
        return None
    where = card.slack.destination
    if where.kind == "dm":
        return _send_to([_first_name(where.label.removeprefix("DM with "))])
    if where.kind == "group_dm":
        return _send_to([_first_name(person) for person in where.label.split(", ")])
    return _send_to([where.label])


def text_key(card: ApprovalCard, _name_of: NameOf, _own: Collection[str]) -> str | None:
    """A text's person, a named group by its name, an unnamed one by its people."""
    if not card.text_message:
        return None
    draft = card.text_message
    # An unnamed group's name is its people.
    unnamed = draft.group and draft.to == ", ".join(draft.people)
    return _send_to(draft.people if unnamed else [draft.to])


def _first_name(who: str) -> str:
    """A person's first name; an address, a phone number or a channel as it is."""
    if "@" in who or who[:1] in "+#(" or who[:1].isdigit():
        return who
    return who.split(" ")[0]
