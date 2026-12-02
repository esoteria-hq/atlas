"""A short confirmation question from the card's current heading, key and plain action."""

from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.kind_views import plain_heading


def question(card: ApprovalCard) -> str:
    """The first truthful question that fits 60 characters, otherwise the card's yes word."""
    heading = card.heading.strip() if card.heading else ""
    if heading.endswith("?") and len(heading) <= 60:
        return heading
    if card.yes_key and card.yes_key.startswith(card.yes_word):
        key = f"{card.yes_word} it{card.yes_key[len(card.yes_word) :]}?"
        if len(key) <= 60:
            return key
    plain = plain_heading(card).rstrip(".?!") + "?"
    if len(plain) <= 60:
        return plain
    yes = card.yes_word
    if len(yes) > 56:
        yes = yes[:55].rstrip() + "…"
    return f"{yes} it?"
