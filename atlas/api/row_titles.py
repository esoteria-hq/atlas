"""Short row words computed from card fields and the current Needs you cohort."""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

_FRAGMENTS = frozenset(
    {
        "a",
        "an",
        "the",
        "to",
        "in",
        "of",
        "for",
        "and",
        "or",
        "with",
        "at",
        "on",
        "from",
        "by",
        "&",
    }
)
_PREFIX = re.compile(r"^(?:(?:re|fwd):\s*)+", re.IGNORECASE)


@dataclass(frozen=True)
class TitleInput:
    card_id: str
    base: str
    summary: str
    subject: str | None
    message: str | None
    proposed_at: float


@dataclass(frozen=True)
class RowWords:
    title: str
    detail: str | None = None


# A title says the whole thing where a row has the room, and the row cuts it where it hasn't: these
# only stop a paragraph from standing as one.
MOST_WORDS = 14
MOST_CHARS = 90


def cut(text: str, *, most_words: int = MOST_WORDS, most_chars: int = MOST_CHARS) -> str:
    """Keep whole words within both budgets, with an ellipsis only when cut."""
    text = " ".join(text.split())
    words = text.split(" ") if text else []
    if len(words) <= most_words and len(text) <= most_chars:
        return text
    kept: list[str] = []
    for word in words[:most_words]:
        if len(" ".join([*kept, word])) > most_chars - 1:
            break
        kept.append(word)
    while kept:
        kept[-1] = kept[-1].rstrip(",;:-")
        if kept[-1].lower() not in _FRAGMENTS and kept[-1]:
            break
        kept.pop()
    return " ".join(kept) + "…"


def words(cards: Sequence[TitleInput], needs_you: frozenset[str]) -> dict[str, RowWords]:
    """Every card's bounded base; only visible Needs you twins share a title budget."""
    result = {card.card_id: RowWords(cut(card.base)) for card in cards}
    twins: dict[str, list[TitleInput]] = defaultdict(list)
    for card in cards:
        if card.card_id in needs_you:
            twins[result[card.card_id].title].append(card)
    for base, cohort in twins.items():
        if len(cohort) < 2:
            continue
        candidates = {card.card_id: _with_differ(base, card) for card in cohort}
        if len(set(candidates.values())) == len(cohort):
            result.update({key: RowWords(title) for key, title in candidates.items()})
            continue
        summaries = Counter(card.summary for card in cohort)
        details = {
            card.card_id: _detail(card, with_message=summaries[card.summary] > 1) for card in cohort
        }
        result.update({card_id: RowWords(base, detail) for card_id, detail in details.items()})
    visible = sorted(
        (card for card in cards if card.card_id in needs_you),
        key=lambda card: (card.proposed_at, card.card_id),
    )
    counts = Counter(result[card.card_id].title for card in visible)
    ordinals: dict[str, int] = defaultdict(int)
    for card in visible:
        row = result[card.card_id]
        if counts[row.title] < 2:
            continue
        ordinals[row.title] += 1
        prefix = f"Item {ordinals[row.title]} · "
        detail = row.detail or _detail(card, with_message=True)
        detail = cut(detail, most_words=21, most_chars=140 - len(prefix))
        result[card.card_id] = RowWords(row.title, prefix + detail)
    return result


def _with_differ(base: str, card: TitleInput) -> str:
    remaining = MOST_WORDS - len(base.split(" "))
    available = MOST_CHARS - len(base) - 2
    if remaining <= 0 or available < 1:
        return base
    suffix = card.summary.partition(": ")[2]
    differ = suffix or _PREFIX.sub("", card.subject or "").strip() or card.message or ""
    if not differ.strip():
        return base
    return base + ": " + cut(differ, most_words=remaining, most_chars=available)


def _detail(card: TitleInput, *, with_message: bool) -> str:
    summary = " ".join(card.summary.split())
    message = cut(card.message or "", most_words=24, most_chars=140) if with_message else ""
    detail = summary + (" · " + message if message and message not in summary else "")
    return cut(detail, most_words=24, most_chars=140)
