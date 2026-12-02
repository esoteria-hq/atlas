"""A forgotten line's topic: the short label a "don't relearn" marker keeps instead of its words,
and which texts are on it (.scratch/atlas-memory/spec.md, Remove and Forget;
docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md). A leaf: memory, the
Rolodex's store and the engine all match against it.

The label is the line's telling words (names first, then the longest), at most four, in the
line's order: "Priya is moving to Lisbon in May." is "Priya moving Lisbon May". A text is on the
topic when it holds most of them (both of two, two of three, three of four), each as a word of
its own in any of its forms (`_FORMS`), so "moved" holds "moving" and "Priya's" holds "Priya", but
"Daniel" doesn't hold "Dan" and one "Salesforce" never holds both "sales" and "Salesforce". A
topic of one word ("Vivek", from "Name: Vivek") is only a line that says no other telling word
("It's Vivek" is on it), so forgetting a name never takes every line that mentions it; memory and
the Rolodex's stores read it by one pattern (`Topic.line_pattern`). A whole window's text (a Glance)
is on it when it mentions it (`Topic.mentioned_in`): most of its words anywhere, a one-word
topic's word alone enough.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

# The most words a label keeps.
LABEL_WORDS = 4
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
# Words too common to say two texts are about the same thing.
COMMON_WORDS = frozenset(
    {
        *("the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has"),
        *("have", "had", "you", "your", "our", "its", "not", "but", "all", "can", "will"),
        *("just", "about", "into", "than", "then", "them", "they", "what", "when", "who"),
        *("how", "out", "any", "now", "also", "been", "there", "their", "more", "some"),
    }
)
# Words that say nothing about what a line is about; memory names "the user" in every line
# (`atlas.memory.addressing`). Memory's searches leave them out too (`memory.matching`).
EMPTY_WORDS = COMMON_WORDS | {
    *("she", "her", "his", "him", "they're", "she's", "he's", "i'm", "it's", "very"),
    *("would", "should", "could", "does", "did", "being", "after", "before", "over"),
    *("user", "user's", "user’s"),
}
_ENDINGS = ("'s", "’s", "ing", "ed", "es", "s")
# A labelled line's label ("Name: "), which a one-word topic reads past.
_LABEL_TEXT = r"[^:\n]{1,30}:"
# What may sit between a line's words: anything but a word's letters and a line break.
_GAP = r"(?:_|[^\w\n])*"
# What follows a word's stem (`stem`) in the word's other forms: "mov" is "move", "moved", "moving"
# and "moves", and "Priya" is "Priya's".
_FORMS = r"(?:e|ings?|ed|es|s)?(?:['’][^\W_]+)*"
# A whole word that tells nothing (`_telling`): one of `EMPTY_WORDS`, or two letters at most.
_QUIET = (
    "(?:"
    + "|".join(re.escape(word) for word in sorted(EMPTY_WORDS, key=len, reverse=True))
    + r"|(?!\d+(?![^\W_]))[^\W_]{1,2})(?![^\W_]|['’][^\W_])"
)


@dataclass(frozen=True)
class Topic:
    """What a marker names: its label, as the user sees it."""

    label: str

    @property
    def stems(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(stem(word) for word in _WORD.findall(self.label)))

    @property
    def needed(self) -> int:
        """How many of its words a text must hold to be on the topic."""
        count = len(self.stems)
        return count if count <= 2 else math.ceil(count * 2 / 3)

    def holds(self, text: str) -> bool:
        """Whether `text` is on the topic."""
        if len(self.stems) <= 1:
            # One rule with the Rolodex's stores, which search by `line_pattern`.
            return bool(self.label.strip()) and bool(self.line_pattern().search(text))
        return self.mentioned_in(text)

    def mentioned_in(self, text: str) -> bool:
        """Whether a whole text, a window's or page's rather than a line, mentions the topic: it
        holds most of its words (`needed`), a topic of one word that word, anywhere and in any
        case. A window says many things, so a name in it is all it takes."""
        if not self.stems:
            return False
        words = {word.casefold() for word in _WORD.findall(text)}
        saying = [
            {
                word
                for word in words
                if word.startswith(each) and re.fullmatch(_forms_of(each), word)
            }
            for each in self.stems
        ]
        return _each_its_own(saying) >= self.needed

    def line_pattern(self) -> re.Pattern[str]:
        """A pattern found in a text when one of its lines is on the topic, for stores scrubbed
        line by line (the Rolodex's pages and their history); for a topic of one word, a line
        that says that word and no other telling word, after a label if any. A pattern can't
        give each of a topic's words a word of its own, as `mentioned_in` does."""
        if not self.stems:
            literal = re.escape(self.label.strip())
            return re.compile(rf"^[ \t]*{literal}[ \t]*$" if literal else r"(?!)", re.MULTILINE)
        if len(self.stems) == 1:
            # Only the whole word: a run of the stem must not split into many ways of reading it.
            said = rf"{_forms_of(self.stems[0])}(?![^\W_]|['’][^\W_])"
            either = rf"(?:{said}|{_QUIET})"
            alone = rf"^(?:{_LABEL_TEXT})?{_GAP}(?:{_QUIET}{_GAP})*{said}{_GAP}(?:{either}{_GAP})*$"
            return re.compile(alone, re.IGNORECASE | re.MULTILINE)
        each = [
            "".join(f"(?=.*{_a_word_of(each)})" for each in chosen)
            for chosen in combinations(self.stems, self.needed)
        ]
        return re.compile(rf"^(?:{'|'.join(each)}).*$", re.IGNORECASE | re.MULTILINE)


def topic_of(words: str) -> Topic:
    """The topic of a line `words` say (a labelled line's words after its label, as the caller
    gives them)."""
    found = [word for word in _WORD.findall(words.strip()) if _telling(word)]
    unique: dict[str, str] = {}
    for word in found:
        unique.setdefault(stem(word), word)
    ranked = sorted(
        enumerate(unique.values()), key=lambda pair: (not pair[1][:1].isupper(), -len(pair[1]))
    )
    kept = sorted(ranked[:LABEL_WORDS])
    label = " ".join(word for _, word in kept) or words.strip()[:40]
    return Topic(label)


def _telling(word: str) -> bool:
    return (len(word) > 2 or word.isdigit()) and word.casefold() not in EMPTY_WORDS


def stem(word: str) -> str:
    """A word with its ending set aside, case aside: "moved" and "moving" are "mov"."""
    folded = word.casefold()
    for ending in _ENDINGS:
        if folded.endswith(ending) and len(folded) - len(ending) >= 3:
            return folded[: -len(ending)]
    return folded


def _forms_of(stemmed: str) -> str:
    """A pattern for a word with this stem, in any of its forms."""
    return rf"{re.escape(stemmed)}{_FORMS}"


def _a_word_of(stemmed: str) -> str:
    """A pattern found where a text says a word with this stem, whole."""
    return rf"(?<![^\W_]){_forms_of(stemmed)}(?![^\W_])"


def _each_its_own(saying: Sequence[set[str]]) -> int:
    """How many of a topic's words can each take a word of the text for its own, `saying[i]` being
    the text's words that say the topic's word `i`."""
    taken: dict[str, int] = {}

    def take(i: int, tried: set[str]) -> bool:
        for word in saying[i] - tried:
            tried.add(word)
            if word not in taken or take(taken[word], tried):
                taken[word] = i
                return True
        return False

    return sum(take(i, set()) for i in range(len(saying)))
