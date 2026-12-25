"""Word ranking shared by GetDynamicTools's word search, Skill's search and AskToConnect's: words
in their simple forms, an exact name first, a word in the name above a word in the description."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

_COMMON = {"the", "my", "for", "and", "with", "from", "show", "on", "to", "in", "of", "is", "it"}
_CJK_CLASS = (
    r"\u1100-\u11ff\u3040-\u309f\u30a0-\u30ff"
    r"\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
)
_CJK_RE = re.compile(f"[{_CJK_CLASS}]+")
_NON_CJK_WORD_RE = re.compile(rf"[^\W_{_CJK_CLASS}]+")
_ASCII_WORD_RE = re.compile(r"[a-z0-9]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_DOUBLED_CONSONANTS = frozenset("bdgmnprt")


@dataclass(frozen=True)
class Entry[T]:
    """One thing to rank: its exact name, the words that count as its name, the words that
    describe it, what the caller gets back, other names that count as exact, and whether it
    comes after the others of its score (an app this server doesn't offer)."""

    name: str
    named: str
    described: str
    item: T
    also: tuple[str, ...] = ()
    later: bool = False


def ranked[T](
    query: str,
    entries: Iterable[Entry[T]],
    limit: int,
    *,
    described_weight: int = 1,
    compound: bool = False,
) -> list[T]:
    """The `limit` best entries for `query`, best first, ties by `later` then name; an entry
    sharing no word with the query is never returned."""
    words = _words(query)
    asked = query.strip() if query.isascii() else unicodedata.normalize("NFKC", query).strip()
    asked_lower = asked.lower() if asked.isascii() else asked.casefold()
    scored: list[tuple[int, bool, str, T]] = []
    for entry in entries:
        named = _name_words(entry.named, include_cjk_unigrams=True)
        described = _words(entry.described, include_cjk_unigrams=True)
        score = 1_000 if asked == entry.name or asked_lower in entry.also else 0
        for word in words:
            if word in named:
                score += 5
            elif word in described or (
                compound
                and any(
                    (len(n) >= 3 and n in word) or (len(word) >= 4 and word in n) for n in named
                )
            ):
                score += described_weight
        if score:
            scored.append((-score, entry.later, entry.name, entry.item))
    return [item for *_, item in sorted(scored, key=lambda scored: scored[:3])[:limit]]


@lru_cache(maxsize=8192)
def _words(text: str, *, include_cjk_unigrams: bool = False) -> frozenset[str]:
    if text.isascii():
        return frozenset(
            _stem(word)
            for word in _ASCII_WORD_RE.findall(text.lower())
            if len(word) > 1 and word not in _COMMON
        )
    normalized = unicodedata.normalize("NFKC", text).casefold()
    tokens: set[str] = set()
    for word in _NON_CJK_WORD_RE.findall(normalized):
        if len(word) <= 1 or word in _COMMON:
            continue
        tokens.add(_stem(word) if word.isascii() else word)
    for run in _CJK_RE.findall(normalized):
        if len(run) == 1:
            tokens.add(run)
        else:
            tokens.update(run[i : i + 2] for i in range(len(run) - 1))
            if include_cjk_unigrams:
                tokens.update(run)
    return frozenset(tokens)


@lru_cache(maxsize=8192)
def _name_words(named: str, *, include_cjk_unigrams: bool = False) -> frozenset[str]:
    return _words(
        _CAMEL_RE.sub(" ", named),
        include_cjk_unigrams=include_cjk_unigrams,
    )


@lru_cache(maxsize=16_384)
def stem_word(word: str) -> str:
    """Simple suffix stemmer shared by lexical skill and tool ranking."""
    for _ in range(2):
        for suffix in ("ing", "ies", "ied", "es", "ed", "s", "e"):
            min_stem = 2 if suffix in {"ies", "ied"} else 3
            if (
                word.endswith(suffix)
                and len(word) - len(suffix) >= min_stem
                and not (suffix in {"s", "es"} and word.endswith("ss"))
            ):
                base = word[: -len(suffix)]
                if suffix in {"ies", "ied"}:
                    word = base + "y"
                elif (
                    suffix in {"ing", "ed"}
                    and len(base) >= 4
                    and base[-1] == base[-2]
                    and base[-1] in _DOUBLED_CONSONANTS
                ):
                    word = base[:-1]
                else:
                    word = base
                break
        else:
            break
    return word


_stem = stem_word
