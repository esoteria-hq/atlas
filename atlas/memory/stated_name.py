"""The user's name and what to call them are kept only as the user stated them: a name read off a
draft, an email address, a signature or a computer's name is a guess, never saved. Grok Bot keeps
a stated value and an inferred one only when nothing is saved
(SetUserAttribute, ~/code/grok-re/system-prompt/tools-all/TOOLS.md:1369); a name has no safe
inferred value, so Atlas keeps only the stated one. UpdateMemory and the memory upkeep both ask
here.

Stated means the user named themself with it, which their words show in one of four ways: they
are little but the name (an answer to "what's your name?"); a cue comes right before it ("I'm
Dana", "my name is Dana", "call me Viv", "I go by Viv"); a sentence opens with it ("It's Dana.",
"This is Dana from Acme", "Dana here"); or they sign off with it ("Thanks, Dana", "— Dana"). A
name their words only mention ("Draft a reply to Dana at Acme") is someone else's.
"""

import re

from atlas.memory.layout import Section

# The sections that hold a name.
NAMED: frozenset[Section] = frozenset({"name", "what_to_call_them"})

_WORD = re.compile(r"[^\W\d_][\w'’-]*")
# A name line's own label, which names nobody.
_LABEL = re.compile(r"^\s*(?:name|what to call them)\s*:", re.IGNORECASE)
# The words around a name in a line ("Call them Dana", "The user goes by Dana").
_AROUND_A_NAME = frozenset(
    {
        "the", "user", "users", "user's", "is", "am", "i", "i'm", "me", "my", "name", "call",
        "them", "they", "their", "signs", "sign", "as", "goes", "by", "prefers", "to", "be",
        "called", "emails",
    }
)  # fmt: skip
# The words that may stand beside a name when the user's words are little but the name.
_BESIDE_A_NAME = frozenset(
    {
        "hi", "hello", "hey", "yes", "oh", "ok", "okay", "it's", "it", "is", "this", "i'm", "im",
        "i", "am", "my", "name", "name's", "the", "here", "just",
    }
)  # fmt: skip
# Where a sentence of the user's begins.
_OPENS = r"(?:^|[.!?\n,]\s*)"
# What comes right before a name the user gives as their own, anywhere in their words.
_NAMING = (
    r"(?<![\w'’-])(?:i['’]?m|i\s+am|my\s+name\s+is|my\s+name['’]s|calls?\s+me|i\s+go\s+by"
    r"|i['’]?m\s+called|i\s+am\s+called)\s+(?:just\s+)?"
)
# What introduces the user only at a sentence's start with the name ending its clause: "It's
# Dana who signs" names someone else.
_INTRODUCING = r"(?:it['’]s|it\s+is|this\s+is|(?:the\s+)?name['’]s)\s+"
_AFTER_AN_INTRODUCTION = r"\s*(?:$|[.,!?\n]|\s(?:here|from|at|with)\b)"
# How a message is closed before the name it is signed with.
_CLOSING = (
    r"(?:thanks|thank\s+you|many\s+thanks|best|best\s+regards|kind\s+regards|regards|cheers"
    r"|sincerely|warmly|yours)\s*[,!.\n]\s*"
)
_DASH = r"(?:[—–]|(?:^|[.!?\n]\s*)-{1,2})\s*"


def states(line: str, said: str) -> bool:
    """Whether the user named themself, in their words `said`, with the name `line` gives: each
    of its capitalised words in order, or each word when none is (a lower-case nickname), less
    the line's own label and the words around a name."""
    words = _WORD.findall(_LABEL.sub("", line))
    named = [w for w in words if w[0].isupper() and w.casefold() not in _AROUND_A_NAME]
    named = named or [w for w in words if w.casefold() not in _AROUND_A_NAME]
    if not named:
        return False
    name = r"(?<![\w'’-])" + r"\s+".join(map(re.escape, named)) + r"(?![\w'’-])"
    ways = (
        rf"{_NAMING}{name}",
        rf"{_OPENS}{_INTRODUCING}{name}{_AFTER_AN_INTRODUCTION}",
        rf"{_OPENS}{name}\s+here\b",
        rf"{_OPENS}{_CLOSING}{name}\W*$",
        rf"{_DASH}{name}\W*$",
    )
    if any(re.search(way, said, re.IGNORECASE) for way in ways):
        return True
    spoken = {word.casefold().replace("’", "'") for word in _WORD.findall(said)}
    beside = spoken - {word.casefold() for word in named}
    return beside <= _BESIDE_A_NAME and bool(re.search(name, said, re.IGNORECASE))
