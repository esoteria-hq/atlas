"""A card's yes word in its forms: under way ("Booking", as its countdown's "Booking in 5 s"),
gone through ("Booked") or not ("Didn't book"), from the yes word the engine names on the card
("Book"), for its outcome (`outcome_views`)."""

import re

# Words whose -ing form isn't the rule's: a last consonant doubled, or a word that isn't a verb.
# The desktop conjugates with these tables too (`YES_FORMS` in the generated contract).
UNDER_WAY = {
    "cancel": "cancelling",
    "drag": "dragging",
    "log": "logging",
    "maybe": "saying maybe",
    "pin": "pinning",
    "plan": "planning",
    "put": "putting",
    "run": "running",
    "set": "setting",
    "stop": "stopping",
    "submit": "submitting",
    "tag": "tagging",
}

# Words whose past form isn't the rule's.
WENT = {
    "buy": "bought",
    "cancel": "cancelled",
    "do": "done",
    "drag": "dragged",
    "log": "logged",
    "maybe": "said maybe",
    "pay": "paid",
    "pin": "pinned",
    "plan": "planned",
    "put": "put",
    "run": "ran",
    "send": "sent",
    "set": "set",
    "spend": "spent",
    "stop": "stopped",
    "submit": "submitted",
    "tag": "tagged",
}


def _verb_of(yes: str) -> tuple[str, list[str]]:
    """The yes's first word, lowercase, and the rest, the rest dropped after a yes of two verbs
    ("Pay and start")."""
    first, *after = yes.split(" ")
    return first.lower(), [] if after[:1] == ["and"] else after


def _capital(words: str) -> str:
    return words[:1].upper() + words[1:]


def under_way(yes: str) -> str:
    """The yes under way: its first word's -ing form, the rest as it is ("Cancelling meeting",
    "Saying maybe", "Spending credits"); a yes of two verbs only the first ("Pay and start":
    "Paying")."""
    word, rest = _verb_of(yes)
    doing = UNDER_WAY.get(word) or (
        f"{word[:-1]}ing"
        if re.search(r"[^aeiouy]e\Z", word) or re.search(r"[^e]ue\Z", word)
        else f"{word}ing"
    )
    return " ".join([_capital(doing), *rest])


def went_through(yes: str) -> str:
    """The yes gone through: its first word's past form, the rest as it is ("Booked", "Spent
    credits", "Added to note")."""
    word, rest = _verb_of(yes)
    went = WENT.get(word) or (
        f"{word}d"
        if word.endswith("e")
        else f"{word[:-1]}ied"
        if re.search(r"[^aeiou]y\Z", word)
        else f"{word}ed"
    )
    return _capital(" ".join([went, *rest]))


def not_through(yes: str) -> str:
    """The yes that didn't go through: "Didn't book", "Didn't spend credits"."""
    word, rest = _verb_of(yes)
    return " ".join(["Didn't", word, *rest])
