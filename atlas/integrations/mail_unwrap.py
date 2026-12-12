"""Join hard-wrapped plain-text email lines while keeping intentional breaks, lists, quotes,
code fences, tables, headers, URLs, sign-offs, and signatures intact."""

import re
from typing import Literal

type LineKind = Literal["blank", "verbatim", "list_item", "continuation", "prose"]

MAX_CANDIDATE_LINE = 100
MIN_MID_SENTENCE_WIDTH = 50
NEAR_WIDTH = 20
FIT_TOLERANCE = 5
MIN_MARGIN_WIDTH = 36
CONFIDENT_MARGIN_WIDTH = 60
MIN_MARGIN_BREAKS = 2

_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*•]|\d+[.)])[ \t]+")
_URL_ONLY = re.compile(r"<?(?:https?://|mailto:|www\.)\S+>?", re.IGNORECASE)
_HEADER = re.compile(r"^[A-Z][A-Za-z0-9 _-]{0,30}:[ \t]+\S")
_RULE_OR_BANNER = re.compile(
    r"^(?:[-_=*]{3,}|-{2,}\s*(?:Forwarded message|Original Message)\s*-{2,})$",
    re.IGNORECASE,
)
_ATTRIBUTION = re.compile(r"^On\b.{3,300}\bwrote:\s*$", re.IGNORECASE)
_CLOSED_END = re.compile(r"[.!?:;][\"')\]”’]*$")
_LEADING_WORD_CHAR = re.compile(r"^[\"'(\[“‘]*(\w)")


def unwrap_hard_wrapped(body: str, *, consistent_margin: bool = True) -> str:
    """Join lines that were hard-wrapped at a fixed column; return `body` unchanged when no joins
    apply."""
    if "\n" not in body and "\r" not in body:
        return body
    normalized = body.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    kinds = _classify_lines(lines)
    candidates = _candidate_breaks(lines, kinds)
    if not candidates:
        return body

    joins = _mid_sentence_joins(lines, candidates)
    if consistent_margin:
        joins |= _consistent_margin_joins(lines, kinds, candidates)
    if not joins:
        return body

    out: list[str] = []
    for index, line in enumerate(lines):
        if index > 0 and (index - 1) in joins:
            out[-1] = f"{out[-1].rstrip()} {line.lstrip()}"
        else:
            out.append(line)
    return "\n".join(out)


def _classify_lines(lines: list[str]) -> list[LineKind]:
    kinds: list[LineKind] = []
    fence: tuple[str, int] | None = None
    in_signature = False
    prev: LineKind = "blank"

    for line in lines:
        if in_signature:
            kind: LineKind = "verbatim"
        elif fence is not None:
            kind = "verbatim"
            if _closes_fence(line, fence):
                fence = None
        elif (opened := _opens_fence(line)) is not None:
            kind = "verbatim"
            fence = opened
        elif line in ("--", "-- "):
            kind = "verbatim"
            in_signature = True
        else:
            kind = _classify_normal_line(line, prev)
        kinds.append(kind)
        prev = kind
    return kinds


def _classify_normal_line(line: str, prev: LineKind) -> LineKind:
    stripped = line.strip()
    if not stripped:
        return "blank"
    if _is_verbatim_line(line, stripped):
        return "verbatim"
    if _LIST_ITEM.match(line):
        return "list_item"
    if line[:1] in (" ", "\t"):
        return "continuation" if prev in ("list_item", "continuation") else "verbatim"
    return "prose"


def _opens_fence(line: str) -> tuple[str, int] | None:
    match = _FENCE.match(line)
    if match is None:
        return None
    marker = match.group(1)
    return marker[0], len(marker)


def _closes_fence(line: str, fence: tuple[str, int]) -> bool:
    char, length = fence
    stripped = line.strip()
    return len(stripped) >= length and set(stripped) == {char}


def _is_verbatim_line(line: str, stripped: str) -> bool:
    return (
        stripped.startswith(">")
        or "\t" in line
        or stripped.startswith("|")
        or line.count("|") >= 2
        or _URL_ONLY.fullmatch(stripped) is not None
        or _RULE_OR_BANNER.fullmatch(stripped) is not None
        or _ATTRIBUTION.match(stripped) is not None
    )


def _candidate_breaks(lines: list[str], kinds: list[LineKind]) -> list[int]:
    candidates: list[int] = []
    for index in range(len(lines) - 1):
        curr_kind, next_kind = kinds[index], kinds[index + 1]
        if next_kind != "continuation" and not (curr_kind == "prose" and next_kind == "prose"):
            continue
        if len(lines[index].rstrip()) > MAX_CANDIDATE_LINE:
            continue
        if _HEADER.match(lines[index + 1].lstrip()) is not None:
            continue
        if _is_signoff_name(lines, kinds, index):
            continue
        candidates.append(index)
    return candidates


def _is_signoff_name(lines: list[str], kinds: list[LineKind], index: int) -> bool:
    at_paragraph_end = index + 2 >= len(lines) or kinds[index + 2] in (
        "blank",
        "verbatim",
        "list_item",
    )
    if not at_paragraph_end:
        return False
    next_stripped = lines[index + 1].strip()
    words = next_stripped.split()
    if not (1 <= len(words) <= 3):
        return False
    if next_stripped[-1] in ".!?":
        return False
    return next_stripped[0].isupper() or lines[index].rstrip().endswith(",")


def _mid_sentence_joins(lines: list[str], candidates: list[int]) -> set[int]:
    mid_breaks = [
        index
        for index in candidates
        if len(lines[index].rstrip()) >= MIN_MID_SENTENCE_WIDTH
        and _is_open_end(lines[index])
        and _starts_lowercase(lines[index + 1])
    ]
    if not mid_breaks:
        return set()
    body_width = max(len(lines[index].rstrip()) for index in mid_breaks)
    joins = set(mid_breaks)
    for index in candidates:
        if _fits_margin(len(lines[index].rstrip()), lines[index + 1], body_width):
            joins.add(index)
    return joins


def _consistent_margin_joins(
    lines: list[str], kinds: list[LineKind], candidates: list[int]
) -> set[int]:
    joins: set[int] = set()
    for group in _paragraph_groups(kinds, candidates):
        width = max(len(lines[index].rstrip()) for index in group)
        if width < MIN_MARGIN_WIDTH:
            continue
        margin_breaks = [
            index
            for index in group
            if _fits_margin(len(lines[index].rstrip()), lines[index + 1], width)
        ]
        if len(margin_breaks) < MIN_MARGIN_BREAKS:
            continue
        if not any(_ends_with_open_lowercase_word(lines[index]) for index in margin_breaks):
            continue
        for index in margin_breaks:
            if width >= CONFIDENT_MARGIN_WIDTH or _starts_lowercase(lines[index + 1]):
                joins.add(index)
    return joins


def _paragraph_groups(kinds: list[LineKind], candidates: list[int]) -> list[list[int]]:
    paragraph_id: list[int] = []
    current = 0
    for kind in kinds:
        if kind in ("blank", "verbatim"):
            current += 1
        paragraph_id.append(current)
    groups: dict[int, list[int]] = {}
    for index in candidates:
        groups.setdefault(paragraph_id[index], []).append(index)
    return list(groups.values())


def _is_open_end(line: str) -> bool:
    left = line.rstrip()
    return bool(left) and _CLOSED_END.search(left) is None


def _starts_lowercase(line: str) -> bool:
    match = _LEADING_WORD_CHAR.match(line.lstrip())
    return bool(match and match.group(1).islower())


def _first_word_len(line: str) -> int:
    stripped = line.lstrip()
    return len(stripped.split(None, 1)[0]) if stripped else 0


def _fits_margin(left_len: int, next_line: str, width: int) -> bool:
    return (
        left_len >= width - NEAR_WIDTH
        and left_len + 1 + _first_word_len(next_line) >= width - FIT_TOLERANCE
    )


def _ends_with_open_lowercase_word(line: str) -> bool:
    left = line.rstrip()
    if not _is_open_end(left):
        return False
    token = left.rsplit(None, 1)[-1].rstrip(",)")
    return bool(token) and token.islower() and any(ch.isalpha() for ch in token)
