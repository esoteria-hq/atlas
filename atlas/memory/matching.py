"""How a memory call finds the line it names: its text as a substring of exactly one line,
typography folded, and a miss answered with the closest lines. Ported from Hermes's
`tools/memory_tool_store.py` (commit 517b5e1, see THIRD_PARTY_NOTICES.md)."""

import re
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from atlas.forgotten_topics import EMPTY_WORDS, stem

# Typography a model retypes differently: quotes and backticks become "'", dashes "-".
_MATCH_FOLD = str.maketrans(
    {
        **dict.fromkeys('"`‘’‚‛“”„‟', "'"),
        **dict.fromkeys("‐‑‒–—―−", "-"),
    }
)
# What a model copies from the prompt's bullets that the line's words don't hold.
_BULLET_MARKUP = re.compile(r"^\s*-\s+")
_WORD = re.compile(r"\w+")
_SHORT_ID = 2
_ASKED_IN = frozenset({"where", "which", "why", "whom", "whose"})
# When and where a line was learned, as the prompt shows it after the line: a model copies it too.
_LEARNED_WORDS = re.compile(
    r"\s*\((?:you said|heard|inferred from what you said)\b[^()]*, [A-Z][a-z]{2} \d{1,2}, \d{4}\)$"
)


def _normalize_for_match(text: str) -> str:
    # A newline over-escaped to a literal backslash-n also counts as whitespace.
    plain = _BULLET_MARKUP.sub("", text.replace("**", ""))
    return " ".join(plain.replace("\\n", " ").translate(_MATCH_FOLD).split())


def substring_matches(entries: list[str], old_text: str) -> list[int]:
    """Entries containing `old_text`: byte-exact first, else typography-folded, else without the
    words the prompt shows after a line for when and where it was learned."""
    if exact := [i for i, entry in enumerate(entries) if old_text in entry]:
        return exact
    needle = _normalize_for_match(old_text)
    if not any(char.isalnum() for char in needle):
        return []
    folded = [_normalize_for_match(entry) for entry in entries]
    if found := [i for i, entry in enumerate(folded) if needle in entry]:
        return found
    bare = _LEARNED_WORDS.sub("", needle)
    if bare == needle or not any(char.isalnum() for char in bare):
        return []
    return [i for i, entry in enumerate(folded) if entry == bare] or [
        i for i, entry in enumerate(folded) if bare in entry
    ]


def find_unique_match(entries: list[str], old_text: str) -> tuple[int | None, bool]:
    """`(index, ambiguous)`. An entry equal to `old_text` wins outright, so a short entry stays
    addressable when a longer one contains it; distinct substring matches are ambiguous."""
    matches = [i for i, entry in enumerate(entries) if entry == old_text]
    matches = matches or substring_matches(entries, old_text)
    if len({entries[i] for i in matches}) > 1:
        return None, True
    return (matches[0] if matches else None), False


def no_match_error(entries: list[str], old_text: str, verb: str, **extra: Any) -> dict[str, Any]:
    """Names the fix: the entries sharing the most words with `old_text`, and a pointer when
    `old_text` spans several lines."""

    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", text.lower()))

    wanted = words(old_text)
    scored = sorted(
        ((len(wanted & words(entry)) / len(wanted), i) for i, entry in enumerate(entries))
        if wanted
        else [],
        key=lambda pair: (-pair[0], pair[1]),
    )
    closest = [entries[i] for score, i in scored[:3] if score >= 0.3]
    hint = " Name ONE line (one fact per line) at a time." if "\n" in old_text.strip() else ""
    where = " (closest_entries below)." if closest else "."
    message = (
        f"No entry matched '{old_text}'.{hint} Retry the {verb} with the text copied verbatim "
        f"from the intended entry{where}"
    )
    return {
        "success": False,
        "error": message,
        **({"closest_entries": closest} if closest else {}),
        **extra,
    }


_EMPTY_DOCS: tuple[int, ...] = ()


@dataclass(frozen=True)
class TermIndex:
    """Inverted index over tokenized texts matching `keyword_score` semantics exactly:
    whole-word match for short terms (<= 2 chars), stem or prefix match otherwise."""

    sorted_words: tuple[str, ...]
    word_postings: dict[str, tuple[int, ...]]
    stem_postings: dict[str, tuple[int, ...]]

    def matching_docs(self, term: str) -> tuple[int, ...] | set[int]:
        """Document indices where `keyword_score({term}, text) > 0`."""
        if len(term) <= _SHORT_ID:
            return self.word_postings.get(term, _EMPTY_DOCS)
        stem_hits = self.stem_postings.get(stem(term), _EMPTY_DOCS)
        words = self.sorted_words
        idx = bisect_left(words, term)
        n = len(words)
        if idx >= n or not words[idx].startswith(term):
            return stem_hits
        end = idx + 1
        while end < n and words[end].startswith(term):
            end += 1
        if not stem_hits and end == idx + 1:
            return self.word_postings[words[idx]]
        matched: set[int] = set(stem_hits)
        for pos in range(idx, end):
            matched.update(self.word_postings[words[pos]])
        return matched


def tokenize_words(text: str) -> list[str]:
    """Lowercase word tokens of `text`, matching `keywords` and `keyword_score`."""
    return _WORD.findall(text.casefold())


def build_term_index(doc_words: Sequence[Iterable[str]]) -> TermIndex:
    """Build a `TermIndex` from per-document lowercase word iterables."""
    word_docs: dict[str, list[int]] = defaultdict(list)
    stem_docs: dict[str, list[int]] = defaultdict(list)
    for order, words in enumerate(doc_words):
        unique_words = words if isinstance(words, set | frozenset) else set(words)
        if not unique_words:
            continue
        stems: set[str] = set()
        for word in unique_words:
            word_docs[word].append(order)
            stemmed = stem(word)
            if stemmed not in EMPTY_WORDS:
                stems.add(stemmed)
        for stemmed in stems:
            stem_docs[stemmed].append(order)
    return TermIndex(
        sorted_words=tuple(sorted(word_docs)),
        word_postings={word: tuple(docs) for word, docs in word_docs.items()},
        stem_postings={stemmed: tuple(docs) for stemmed, docs in stem_docs.items()},
    )


def keywords_from_words(words_lists: Sequence[Sequence[str]], unique_words: set[str]) -> set[str]:
    """Equivalent to `keywords(" ".join(texts))` from already-tokenized lowercase word lists."""
    telling = {w for w in unique_words if len(w) > _SHORT_ID} - EMPTY_WORDS - _ASKED_IN
    if telling:
        return telling
    total = sum(len(part) for part in words_lists)
    if total == 1:
        only = next(part[0] for part in words_lists if part)
        if len(only) <= _SHORT_ID:
            return {only}
    return set()


def keywords(query: str) -> set[str]:
    """A search's terms: the query's distinctive words, case aside; for a query of one short
    identifier ("US", "$40"), that word; none for any other."""
    words = _WORD.findall(query.casefold())
    short_id = {words[0]} if len(words) == 1 and len(words[0]) <= _SHORT_ID else set[str]()
    return _telling(query) or short_id


def keyword_score(terms: set[str], text: str) -> int:
    """How many of `terms` one of `text`'s words says: it starts with the term, or is another
    form of it ("pricing" for "prices"), case aside; a short identifier only as a whole word, so
    "US" is never the start of "user"."""
    held = set(_WORD.findall(text.casefold()))
    # "users" is no form of "the user", whom every other line names.
    stems = {stem(word) for word in held} - EMPTY_WORDS
    return sum(
        term in held
        if len(term) <= _SHORT_ID
        else stem(term) in stems or any(word.startswith(term) for word in held)
        for term in terms
    )


def sharing_words(entries: list[str], text: str, limit: int) -> list[int]:
    """The entries sharing the most words with `text` (at least one, in any of its forms, words of
    three letters or more that tell what a text is about), best first, then in order; at most
    `limit`."""
    wanted = _stems(text)
    scored = [
        (-shared, i) for i, entry in enumerate(entries) if (shared := len(_stems(entry) & wanted))
    ]
    return [i for _, i in sorted(scored)[:limit]]


def _telling(text: str) -> set[str]:
    found = {word for word in _WORD.findall(text.casefold()) if len(word) > _SHORT_ID}
    return found - EMPTY_WORDS - _ASKED_IN


def _stems(text: str) -> set[str]:
    return {stem(word) for word in _telling(text)} - EMPTY_WORDS
