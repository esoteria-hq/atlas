"""Whether a source file's text could define a symbol, told without parsing it, so `CodeSymbols`
parses only the files that could."""

import re
import unicodedata
from functools import lru_cache

_MAX_SEARCHABLE_CHARS = 200


def strip_comments_and_strings(line: str, *, in_block: bool) -> tuple[str, bool]:
    out: list[str] = []
    idx, length, quote = 0, len(line), None
    while idx < length:
        ch, nxt = line[idx], line[idx + 1] if idx + 1 < length else ""
        if in_block:
            if ch == "*" and nxt == "/":
                in_block, idx = False, idx + 2
            else:
                idx += 1
            continue
        if quote is not None:
            if ch == "\\" and idx + 1 < length:
                idx += 2
                continue
            if ch == quote:
                quote = None
            idx += 1
            continue
        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            in_block, idx = True, idx + 2
            continue
        if ch in ('"', "'", "`"):
            quote, idx = ch, idx + 1
            continue
        out.append(ch)
        idx += 1
    return "".join(out), in_block


def searchable_parts(query: str) -> list[str]:
    """The lowercase names a file must hold to define `query`; none when only parsing can tell."""
    if not query.isascii() or len(query) > _MAX_SEARCHABLE_CHARS:
        return []
    return query.lower().split(".")


@lru_cache(maxsize=64)
def _split_name_patterns(part: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    starts = "|".join(re.escape(part[:cut]) for cut in range(1, len(part)))
    ends = "|".join(re.escape(part[cut:]) for cut in range(1, len(part)))
    return (
        re.compile(rf"""(?:{starts})(?:/\*|["'`])"""),
        re.compile(rf"""(?:\*/|["'`])(?:{ends})"""),
    )


def _holds_split_name(lowered: str, part: str) -> bool:
    """Whether dropping a comment or string, as the line rules do, joins `part` together."""
    if len(part) < 2:
        return False
    start, end = _split_name_patterns(part)
    at = 0
    while opened := start.search(lowered, at):
        line_start = lowered.rfind("\n", 0, opened.start()) + 1
        line_end = lowered.find("\n", opened.end())
        at = len(lowered) if line_end < 0 else line_end
        if end.search(lowered, opened.end(), at) and any(
            part in strip_comments_and_strings(line, in_block=in_block)[0]
            for line in lowered[line_start:at].splitlines()
            for in_block in (False, True)
        ):
            return True
    return False


def could_define(source: str, parts: list[str], *, python: bool) -> bool:
    """Whether `source` could define a symbol named with every one of `parts` (lowercase ASCII)."""
    lowered = source.lower()
    missing = [part for part in parts if part not in lowered]
    if not missing:
        return True
    if python:
        # Python reads names in NFKC form: a source `ﬁnd` defines `find`.
        if source.isascii():
            return False
        normalized = unicodedata.normalize("NFKC", source).lower()
        return all(part in normalized for part in missing)
    return all(_holds_split_name(lowered, part) for part in missing)
