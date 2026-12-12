"""Word ranking shared by GetDynamicTools's word search, Skill's search and AskToConnect's: words
in their simple forms, an exact name first, a word in the name above a word in the description."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

_COMMON = {"the", "my", "for", "and", "with", "from", "show", "on", "to", "in", "of", "is", "it"}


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
    scored: list[tuple[int, bool, str, T]] = []
    for entry in entries:
        named, described = _name_words(entry.named), _words(entry.described)
        asked = query.strip()
        score = 1_000 if asked == entry.name or asked.lower() in entry.also else 0
        score += sum(
            5
            if word in named
            else described_weight
            if word in described
            or (
                compound
                and any(
                    (len(n) >= 3 and n in word) or (len(word) >= 4 and word in n) for n in named
                )
            )
            else 0
            for word in words
        )
        if score:
            scored.append((-score, entry.later, entry.name, entry.item))
    return [item for *_, item in sorted(scored, key=lambda scored: scored[:3])[:limit]]


def _words(text: str) -> set[str]:
    return {
        _stem(word)
        for word in re.findall(r"[a-z0-9]+", text.lower())
        if len(word) > 1 and word not in _COMMON
    }


def _name_words(named: str) -> set[str]:
    return _words(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", named))


def _stem(word: str) -> str:
    for _ in range(2):
        for suffix in ("ing", "ies", "es", "ed", "s", "e"):
            if (
                word.endswith(suffix)
                and len(word) - len(suffix) >= 3
                and not (suffix in {"s", "es"} and word.endswith("ss"))
            ):
                word = word[: -len(suffix)] + ("y" if suffix == "ies" else "")
                break
        else:
            break
    return word
