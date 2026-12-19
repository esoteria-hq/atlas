"""Unicode-obfuscation-resistant PCI (payment card, CVV, expiry) and invisible-char scrubbing."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

PciKind = Literal["card", "cvv", "expiry", "ssn"]

_INVISIBLE_EXTRA = frozenset(
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180e"
    "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
    "\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069\ufeff\uffa0"
)
_DASHES = frozenset("\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d")
# Every PCI match (card, CVV, expiry, SSN) requires at least 3 ASCII digits once normalized.
_HAS_THREE_DIGITS = re.compile(r"\d[^\d]*\d[^\d]*\d")

_CARD_CANDIDATE = re.compile(r"(?<![A-Za-z0-9_])(?:\d[\s.\-]?){12,18}\d(?![A-Za-z0-9_])")
_CARD_CONTEXT = re.compile(
    r"(?i)\b(?:visa|mastercard|mc|amex|american\s+express|discover|jcb|diners|unionpay|"
    r"card|debit|credit|pan|cc|billing)\b"
)
_LABELED_PATTERNS: tuple[tuple[PciKind, re.Pattern[str]], ...] = (
    (
        "cvv",
        re.compile(
            r"(?i)(?<![A-Za-z0-9_])(?:cvv2?|cvc2?|cid|security\s*code|card\s*code)\b"
            r"[\s:=#-]*(\d{3,4})(?![A-Za-z0-9_])"
        ),
    ),
    (
        "expiry",
        re.compile(
            r"(?i)(?<![A-Za-z0-9_])(?:exp(?:ir(?:y|es|ation))?|valid\s*thru)\b"
            r"[\s:=#-]*((?:0?[1-9]|1[0-2])\s*/\s*(?:\d{2}|\d{4}))(?![A-Za-z0-9_])"
        ),
    ),
    (
        "ssn",
        re.compile(
            r"(?i)(?<![A-Za-z0-9_])(?:ssn|social\s+security(?:\s+number)?)\b"
            r"[\s:=#-]*(\d{3}-\d{2}-\d{4})(?![A-Za-z0-9_])"
        ),
    ),
)


@dataclass(frozen=True)
class PciMatch:
    kind: PciKind
    start: int
    end: int
    obfuscated: bool


def _is_invisible(ch: str) -> bool:
    code = ord(ch)
    return (
        ch in _INVISIBLE_EXTRA
        or 0xFE00 <= code <= 0xFE0F
        or 0xE0100 <= code <= 0xE01EF
        or unicodedata.category(ch) == "Cf"
    )


def strip_invisible(text: str) -> str:
    """Return `text` without invisible format/zero-width characters."""
    return text if text.isascii() else "".join(ch for ch in text if not _is_invisible(ch))


def _fold_char(ch: str) -> tuple[str, bool]:
    if ch in _DASHES:
        return "-", True
    if not ch.isascii():
        folded = unicodedata.normalize("NFKC", ch)
        if len(folded) == 1 and folded.isascii():
            return folded, True
        try:
            digit = unicodedata.digit(ch)
        except ValueError:
            digit = -1
        if 0 <= digit <= 9:
            return str(digit), True
    return ch, False


def _normalize_for_pci(text: str) -> tuple[str, list[int], list[bool]]:
    """Strip invisible chars and fold Unicode digits/dashes to ASCII while mapping offsets back."""
    out_chars: list[str] = []
    index_map: list[int] = []
    obf_flags: list[bool] = []
    dropped_invisible = False
    for idx, ch in enumerate(text):
        if ch.isascii():
            out_chars.append(ch)
            index_map.append(idx)
            obf_flags.append(dropped_invisible)
            dropped_invisible = False
            continue
        if _is_invisible(ch):
            dropped_invisible = True
            continue
        folded, was_folded = _fold_char(ch)
        out_chars.append(folded)
        index_map.append(idx)
        obf_flags.append(was_folded or dropped_invisible)
        dropped_invisible = False
    return "".join(out_chars), index_map, obf_flags


def _luhn_valid(digits: str) -> bool:
    """True when `digits` is 13-19 ASCII digits and satisfies the Luhn checksum."""
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    for offset, ch in enumerate(reversed(digits)):
        n = ord(ch) - 48
        if offset % 2 == 1:
            n = n * 2 - (9 if n * 2 > 9 else 0)
        total += n
    return total % 10 == 0


def _known_card_prefix(digits: str) -> bool:
    length = len(digits)
    is_visa = digits.startswith("4") and length in (13, 16, 19)
    is_mc = length == 16 and (
        digits[:2] in ("51", "52", "53", "54", "55") or 2221 <= int(digits[:4]) <= 2720
    )
    is_amex = length == 15 and digits[:2] in ("34", "37")
    is_discover = 16 <= length <= 19 and (
        digits.startswith(("6011", "65", "62"))
        or 644 <= int(digits[:3]) <= 649
        or 622126 <= int(digits[:6]) <= 622925
    )
    is_jcb = 16 <= length <= 19 and 3528 <= int(digits[:4]) <= 3589
    is_diners = 14 <= length <= 19 and (
        300 <= int(digits[:3]) <= 305 or digits[:2] in ("36", "38", "39")
    )
    return is_visa or is_mc or is_amex or is_discover or is_jcb or is_diners


def _span_in_original(
    norm_start: int,
    norm_end: int,
    index_map: list[int],
    obf_flags: list[bool],
    orig_len: int,
) -> tuple[int, int, bool]:
    orig_start = index_map[norm_start]
    orig_end = index_map[norm_end - 1] + 1 if norm_end < len(index_map) else orig_len
    obfuscated = any(obf_flags[norm_start:norm_end]) or (orig_end - orig_start) > (
        norm_end - norm_start
    )
    return orig_start, orig_end, obfuscated


def _find_card_matches(
    norm: str, index_map: list[int], obf_flags: list[bool], orig_len: int
) -> list[PciMatch]:
    found: list[PciMatch] = []
    for m in _CARD_CANDIDATE.finditer(norm):
        digits = "".join(ch for ch in m.group(0) if ch.isdigit())
        if not _luhn_valid(digits):
            continue
        window = norm[max(0, m.start() - 32) : min(len(norm), m.end() + 24)]
        has_ctx = bool(_CARD_CONTEXT.search(window))
        if not (_known_card_prefix(digits) or has_ctx):
            continue
        if m.start() > 0 and norm[m.start() - 1] == "#" and not has_ctx:
            continue
        s, e, obf = _span_in_original(m.start(), m.end(), index_map, obf_flags, orig_len)
        found.append(PciMatch("card", s, e, obf))
    return found


def _find_card_matches_ascii(text: str) -> list[PciMatch]:
    found: list[PciMatch] = []
    for m in _CARD_CANDIDATE.finditer(text):
        digits = "".join(ch for ch in m.group(0) if ch.isdigit())
        if not _luhn_valid(digits):
            continue
        window = text[max(0, m.start() - 32) : min(len(text), m.end() + 24)]
        has_ctx = bool(_CARD_CONTEXT.search(window))
        if not (_known_card_prefix(digits) or has_ctx):
            continue
        if m.start() > 0 and text[m.start() - 1] == "#" and not has_ctx:
            continue
        found.append(PciMatch("card", m.start(), m.end(), obfuscated=False))
    return found


def _merge_matches(matches: list[PciMatch]) -> list[PciMatch]:
    matches.sort(key=lambda item: (item.start, -item.end))
    merged: list[PciMatch] = []
    for item in matches:
        if merged and item.start < merged[-1].end:
            prev = merged[-1]
            if item.end > prev.end:
                merged[-1] = PciMatch(
                    prev.kind, prev.start, item.end, prev.obfuscated or item.obfuscated
                )
        else:
            merged.append(item)
    return merged


def find_pci(text: str) -> list[PciMatch]:
    """Find payment cards, CVVs, card expiries, and labeled SSNs even across Unicode obfuscation."""
    if not text:
        return []
    if text.isascii():
        if _HAS_THREE_DIGITS.search(text) is None:
            return []
        matches = _find_card_matches_ascii(text)
        for kind, pattern in _LABELED_PATTERNS:
            for m in pattern.finditer(text):
                matches.append(PciMatch(kind, m.start(1), m.end(1), obfuscated=False))
        return _merge_matches(matches) if len(matches) > 1 else matches
    norm, index_map, obf_flags = _normalize_for_pci(text)
    if not norm or _HAS_THREE_DIGITS.search(norm) is None:
        return []
    matches = _find_card_matches(norm, index_map, obf_flags, len(text))
    for kind, pattern in _LABELED_PATTERNS:
        for m in pattern.finditer(norm):
            s, e, obf = _span_in_original(m.start(1), m.end(1), index_map, obf_flags, len(text))
            matches.append(PciMatch(kind, s, e, obf or any(obf_flags[m.start() : m.end()])))
    return _merge_matches(matches) if len(matches) > 1 else matches


def holds_pci(text: str) -> bool:
    """True when `text` contains a payment card, CVV, card expiry, or labeled SSN."""
    return bool(find_pci(text))


def scrub_pci(text: str, mask: str = "[REDACTED]") -> str:
    """Replace every PCI match in `text` with `mask`, preserving surrounding text."""
    matches = find_pci(text)
    if not matches:
        return text
    parts: list[str] = []
    cursor = 0
    for item in matches:
        parts.append(text[cursor : item.start])
        parts.append(mask)
        cursor = item.end
    parts.append(text[cursor:])
    return "".join(parts)


def redact_pattern_through_invisible(text: str, pattern: re.Pattern[str], mask: str) -> str:
    """Apply `pattern` even when invisible Unicode characters are inserted inside the token."""
    if text.isascii():
        return pattern.sub(mask, text)
    norm, index_map, _ = _normalize_for_pci(text)
    found = list(pattern.finditer(norm))
    if not found:
        return pattern.sub(mask, text)
    parts: list[str] = []
    cursor = 0
    for m in found:
        orig_start = index_map[m.start()]
        orig_end = index_map[m.end() - 1] + 1
        parts.append(text[cursor:orig_start])
        parts.append(mask)
        cursor = orig_end
    parts.append(text[cursor:])
    return "".join(parts)
