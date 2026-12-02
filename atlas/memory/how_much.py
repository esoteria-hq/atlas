"""Whether words say only how much or how often Atlas brings the user, naming no topic, person or
kind of card ("be quieter", "bring me less stuff", "you're bringing me too much"). That is the
level (SetWritingFirst's `level`, config.yaml's `bringing:`), never a Preference: the Decision
model reads every Preference as the user's rule, and a general "bring less" there kept a buyer's
email from waking Atlas (live, 2026-11-19). UpdateMemory refuses such a Preference, the memory
upkeep leaves it out, and one saved before either did moves to the level as the engine starts
(`store.how_much_moved`).

The check is sure in one direction only. Words count as only how much when they carry a word of
amount and every other word names nothing (a pronoun, "cards", "stuff", "surface"), so a line
naming anything else ("podcast", "Acme", "CI", "about") always passes and a Preference about a
topic, person or kind is never refused. A general line in words this list lacks gets through:
the chat's instructions and SetWritingFirst's result say no Preference is saved for the level."""

import re


def _listed(words: str) -> frozenset[str]:
    return frozenset(words.split())


# Words that say how much or how often, which a general ask turns on.
_AMOUNT = _listed(
    "less fewer quieter quiet quietly calmer calm louder proactive proactively eager eagerly noisy"
    " noise chatty overwhelming overwhelmed spammy volume often frequently"
)
# Of those, the words that ask for more, and the words that ask for less.
_MORE = _listed("louder proactive proactively eager eagerly")
_LESS = _AMOUNT - _MORE - _listed("volume often frequently")
# "too much", "so many": an amount said in two words.
_AMOUNT_PAIRS = frozenset({("too", "much"), ("too", "many"), ("so", "much"), ("so", "many")})
# "more" says an amount only beside a word for bringing ("bring me more"), never in "tell me more".
_BRINGING = _listed(
    "bring bringing brings brought raise raising raised flag flagging flagged surface surfacing"
    " surfaced show showing shown"
)
# Words a Preference can't name a topic, person or kind of card by.
_NAMES_NOTHING = (
    _AMOUNT
    | _BRINGING
    | _listed(
        "a an the me my i i'm im you you're youre your yourself it it's its them their they to of"
        " on in at for with and or but so too very really just only all any some lot lots be been"
        " being is are was am do does did don't dont doesn't not no please can could would should"
        " will i'd i'll way bit little much many more most least than rather that this these those"
        " what which who how when stuff things thing everything anything nothing something rest"
        " else own up out down back now from here there hey ok okay thanks thank lately recently"
        " always never stop keep start get getting go going turn tone dial cut need needs needed"
        " want wants wanted like matter matters important clearly truly actually user user's"
        " atlas attention cards card updates update suggestions suggestion alerts alert messages"
        " message items item notifications notification notify ping pinging pings pinged buzz"
        " interrupt interrupting leave skip drop sweeping notice notices noticing worth judge"
        " useful relevant essential necessary critical urgent key high signal bar threshold"
        " filter hold holding push pushing level overall general generally feed minor small send"
        " sending tell telling prefers prefer hear hearing check checking"
    )
)
# Words that say the complaint is about the notifications themselves, which lowers the number.
_NOTIFYING = _listed(
    "notifications notification notify notifying ping pinging pings pinged buzz buzzing interrupt"
    " interrupting interruptions"
)
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def only_how_much(words: str) -> bool:
    """Whether `words` say only how much or how often Atlas brings, naming nothing else."""
    said = _words(words)
    amount = (
        any(word in _AMOUNT for word in said)
        or any(pair in _AMOUNT_PAIRS for pair in zip(said, said[1:], strict=False))
        or ("more" in said and any(word in _BRINGING for word in said))
    )
    return amount and all(word in _NAMES_NOTHING for word in said)


def asks_for_more(words: str) -> bool:
    """Whether words that say only how much Atlas brings (`only_how_much`) ask for more, not less:
    a word for more ("proactive", "eager", "more" beside a word for bringing) and none for less."""
    said = _words(words)
    more = any(word in _MORE for word in said) or (
        "more" in said and any(word in _BRINGING for word in said)
    )
    less = any(word in _LESS for word in said) or any(
        pair in _AMOUNT_PAIRS for pair in zip(said, said[1:], strict=False)
    )
    return more and not less


def about_the_notifications(words: str) -> bool:
    """Whether `words` complain of the notifications themselves ("stop pinging me", "check in
    less") or name a number, which SetWritingFirst's number answers rather than the level."""
    said = _words(words)
    checks_in = ("check", "in") in zip(said, said[1:], strict=False)
    return checks_in or any(word in _NOTIFYING or word.isdigit() for word in said)


def _words(words: str) -> list[str]:
    return _WORD.findall(words.casefold().replace("’", "'"))
