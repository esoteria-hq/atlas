"""How the skill list cuts a description to a length: its "Use when…" sentence kept, and the cut at
a sentence, clause or word end, never mid-word or on a dangling word."""

import re
from functools import lru_cache

MARK = "…"

_TRIGGER = re.compile(
    r"use (?:(?:this|it) (?:skill )?)?"
    r"(?:when|whenever|for|before|after|if|during|only|once|to|on|in)\b"
    r"|this skill (?:should be used|is used|applies)\b"
    r"|(?:read|load|invoke|apply|consult|call|run|pick|reach for) (?:this |it )?(?:skill )?"
    r"(?:when|whenever|before|if|for)\b"
    r"|trigger(?:s|ed)? (?:on|when|by)\b|when (?:the |a )?user\b|whenever\b"
    r"|(?:best|ideal|good) for\b|(?:always|must|should) (?:use|read|load)\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.!?][\"')\]”’]*(?= )")
_ABBREVIATION = re.compile(r"(?:^|[\s(])(?:e\.g|i\.e|etc|vs|cf)\.$", re.IGNORECASE)
_DANGLING = frozenset(
    [
        "a",
        "about",
        "across",
        "after",
        "against",
        "all",
        "among",
        "an",
        "and",
        "any",
        "around",
        "as",
        "at",
        "before",
        "between",
        "beyond",
        "both",
        "but",
        "by",
        "cannot",
        "during",
        "each",
        "every",
        "except",
        "for",
        "from",
        "her",
        "his",
        "in",
        "into",
        "its",
        "like",
        "my",
        "never",
        "no",
        "nor",
        "not",
        "of",
        "on",
        "or",
        "our",
        "over",
        "per",
        "plus",
        "such",
        "than",
        "that",
        "the",
        "their",
        "these",
        "this",
        "those",
        "through",
        "to",
        "under",
        "unless",
        "until",
        "upon",
        "versus",
        "via",
        "which",
        "who",
        "with",
        "within",
        "without",
        "your",
        "e.g",
        "i.e",
    ]
)
_LOOSE_END = " .!?,;:-–—/([{“‘"
_SENTENCE, _CLAUSE, _WORD = 3, 2, 1


@lru_cache(maxsize=4096)
def _analyze(description: str) -> tuple[str, ...] | None:
    if _TRIGGER.match(description) or not _TRIGGER.search(description):
        return None
    sentences = _sentences(description)
    trigger = next(
        (i for i, sentence in enumerate(sentences) if i and _TRIGGER.match(sentence)), None
    )
    if trigger is None:
        return None
    kept = {trigger}
    candidates = [_laid_out(sentences, kept)]
    for index in range(len(sentences)):
        if index not in kept:
            kept = kept | {index}
            candidates.append(_laid_out(sentences, kept))
    return tuple(candidates)


@lru_cache(maxsize=16_384)
def cut(description: str, longest: int) -> str:
    """`description` in at most `longest` characters, unchanged when it fits."""
    if len(description) <= longest:
        return description
    candidates = _analyze(description)
    if candidates is not None and len(candidates[0]) <= longest:
        chosen = candidates[0]
        for candidate in candidates[1:]:
            if len(candidate) > longest:
                break
            chosen = candidate
        return chosen
    return _at_a_break(description, longest - len(MARK))


def is_cut_of(listed: str, description: str) -> bool:
    """Whether `listed` is `description` or what `cut` could make of it: its parts in order in it,
    or, with no "…", its last sentences."""
    if MARK not in listed:
        return listed == description or description.endswith(" " + listed)
    at = 0
    for part in listed.split(MARK):
        if part := part.strip():
            at = description.find(part, at)
            if at == -1:
                return False
            at += len(part)
    return len(listed) <= len(description)


def _sentences(text: str) -> list[str]:
    sentences: list[str] = []
    start = 0
    for end in _SENTENCE_END.finditer(text):
        stop = end.start()
        if not _inside(text, end.end()) and not _abbreviation(
            text[max(start, stop - 5) : stop + 1]
        ):
            sentences.append(text[start : end.end()])
            start = end.end() + 1
    return [*sentences, text[start:]] if start < len(text) else sentences


def _inside(text: str, end: int) -> bool:

    def count(mark: str) -> int:
        return text.count(mark, 0, end)

    return bool(
        count("`") % 2
        or count('"') % 2
        or count("(") > count(")")
        or count("[") > count("]")
        or count("“") > count("”")
    )


def _laid_out(sentences: list[str], kept: set[int]) -> str:
    parts: list[str] = []
    for index in sorted(kept):
        if parts and index - 1 not in kept:
            parts[-1] = parts[-1].rstrip(".!?") + MARK
        parts.append(sentences[index])
    text = " ".join(parts)
    return text.rstrip(".!?") + MARK if max(kept) < len(sentences) - 1 else text


def _at_a_break(text: str, budget: int) -> str:
    back = budget // 4
    sentence_floor, clause_floor = budget - min(40, back), budget - min(25, back)
    clause = word = None
    has_backtick = "`" in text
    index = budget + 1
    while (index := text.rfind(" ", 1, index)) > 0:
        if index < sentence_floor and word is not None:
            break
        if has_backtick and text.count("`", 0, index) % 2:
            continue
        strength = _strength(text, index)
        if strength == _SENTENCE and index >= sentence_floor:
            return _tidied(text[:index])
        if strength == _CLAUSE and index >= clause_floor and clause is None:
            clause = index
        word = word or index
    end = clause or word
    return _tidied(text[:end]) if end else text[: max(budget, 0)].rstrip() + MARK


def _strength(text: str, space: int) -> int:
    end = space - 1
    while end > 0 and text[end] in "\"')]”’":
        end -= 1
    if text[end] in ".!?" and not _abbreviation(text[max(0, end - 5) : end + 1]):
        return _SENTENCE
    after = text[space + 1 : space + 3]
    if text[space - 1] in ",;:" or after[:1] in ("—", "–", "(", "[") or after == "- ":
        return _CLAUSE
    return _WORD


def _abbreviation(ending: str) -> bool:
    return bool(_ABBREVIATION.search(ending))


def _tidied(kept: str) -> str:
    tidy = kept.rstrip(_LOOSE_END)
    head, _, last = tidy.rpartition(" ")
    while head and last.lower() in _DANGLING:
        tidy = head.rstrip(_LOOSE_END)
        head, _, last = tidy.rpartition(" ")
    return (tidy or kept.rstrip()) + MARK
