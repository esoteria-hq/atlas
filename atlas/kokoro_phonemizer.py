"""Pure-Python Apache-2.0 English text normalization and Kokoro-82M IPA phonemization over
`hexgrad/misaki` lexicons (zero GPL dependencies)."""

import re
from typing import Any, cast

MAX_PHONEME_TOKENS = 450

KOKORO_VOCAB: dict[str, int] = {
    ";": 1,
    ":": 2,
    ",": 3,
    ".": 4,
    "!": 5,
    "?": 6,
    "—": 9,
    "…": 10,
    '"': 11,
    "(": 12,
    ")": 13,
    "“": 14,
    "”": 15,
    " ": 16,
    "̃": 17,
    "ʣ": 18,
    "ʥ": 19,
    "ʦ": 20,
    "ʨ": 21,
    "ᵝ": 22,
    "ꭧ": 23,
    "A": 24,
    "I": 25,
    "O": 31,
    "Q": 33,
    "S": 35,
    "T": 36,
    "W": 39,
    "Y": 41,
    "ᵊ": 42,
    "a": 43,
    "b": 44,
    "c": 45,
    "d": 46,
    "e": 47,
    "f": 48,
    "h": 50,
    "i": 51,
    "j": 52,
    "k": 53,
    "l": 54,
    "m": 55,
    "n": 56,
    "o": 57,
    "p": 58,
    "q": 59,
    "r": 60,
    "s": 61,
    "t": 62,
    "u": 63,
    "v": 64,
    "w": 65,
    "x": 66,
    "y": 67,
    "z": 68,
    "ɑ": 69,
    "ɐ": 70,
    "ɒ": 71,
    "æ": 72,
    "β": 75,
    "ɔ": 76,
    "ɕ": 77,
    "ç": 78,
    "ɖ": 80,
    "ð": 81,
    "ʤ": 82,
    "ə": 83,
    "ɚ": 85,
    "ɛ": 86,
    "ɜ": 87,
    "ɟ": 90,
    "ɡ": 92,
    "ɥ": 99,
    "ɨ": 101,
    "ɪ": 102,
    "ʝ": 103,
    "ɯ": 110,
    "ɰ": 111,
    "ŋ": 112,
    "ɳ": 113,
    "ɲ": 114,
    "ɴ": 115,
    "ø": 116,
    "ɸ": 118,
    "θ": 119,
    "œ": 120,
    "ɹ": 123,
    "ɾ": 125,
    "ɻ": 126,
    "ʁ": 128,
    "ɽ": 129,
    "ʂ": 130,
    "ʃ": 131,
    "ʈ": 132,
    "ʧ": 133,
    "ʊ": 135,
    "ʋ": 136,
    "ʌ": 138,
    "ɣ": 139,
    "ɤ": 140,
    "χ": 142,
    "ʎ": 143,
    "ʒ": 147,
    "ʔ": 148,
    "ˈ": 156,
    "ˌ": 157,
    "ː": 158,
    "ʰ": 162,
    "ʲ": 164,
    "↓": 169,
    "→": 171,
    "↗": 172,
    "↘": 173,
    "ᵻ": 177,
}

_BREAK_IDS = frozenset({1, 2, 3, 4, 5, 6, 9, 10, 16})
_SENTENCE_BREAK_IDS = frozenset({4, 5, 6, 10})

_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_ORDINAL_IRREGULAR = {
    "one": "first",
    "two": "second",
    "three": "third",
    "five": "fifth",
    "eight": "eighth",
    "nine": "ninth",
    "twelve": "twelfth",
}
_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bMr\."), "Mister"),
    (re.compile(r"\bMrs\."), "Missus"),
    (re.compile(r"\bMs\."), "Miz"),
    (re.compile(r"\bDr\."), "Doctor"),
    (re.compile(r"\bSt\."), "Saint"),
    (re.compile(r"\bvs\.", re.I), "versus"),
    (re.compile(r"\betc\.", re.I), "etcetera"),
    (re.compile(r"\be\.g\.", re.I), "for example"),
    (re.compile(r"\bi\.e\.", re.I), "that is"),
)
_CURRENCY = re.compile(r"\$(\d[\d,]*)(?:\.(\d{1,2}))?\b")
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*(am|pm|a\.m\.|p\.m\.))?\b", re.I)
_PERCENT = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)%")
_ORDINAL = re.compile(r"\b(\d+)(st|nd|rd|th)\b", re.I)
_DECIMAL = re.compile(r"\b(\d[\d,]*)\.(\d+)\b")
_INTEGER = re.compile(r"\b(\d[\d,]*)\b")
_TOKEN = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*|[;:,.\-!?—…\"()“”]")

_DIGRAPH_IPA: tuple[tuple[str, str], ...] = (
    ("tion", "ʃən"),
    ("sion", "ʒən"),
    ("ough", "oʊ"),
    ("igh", "I"),
    ("tch", "ʧ"),
    ("ch", "ʧ"),
    ("sh", "ʃ"),
    ("th", "θ"),
    ("ph", "f"),
    ("ng", "ŋ"),
    ("qu", "kw"),
    ("ck", "k"),
    ("ee", "i"),
    ("oo", "u"),
    ("ea", "i"),
    ("ai", "A"),
    ("ay", "A"),
    ("oa", "O"),
    ("ou", "W"),
    ("ow", "O"),
    ("oi", "Y"),
    ("oy", "Y"),
    ("au", "ɔ"),
    ("aw", "ɔ"),
    ("ar", "ɑɹ"),
    ("er", "ɚ"),
    ("ir", "ɜɹ"),
    ("or", "ɔɹ"),
    ("ur", "ɜɹ"),
)
_LETTER_IPA: dict[str, str] = {
    "a": "æ",
    "b": "b",
    "c": "k",
    "d": "d",
    "e": "ɛ",
    "f": "f",
    "g": "ɡ",
    "h": "h",
    "i": "ɪ",
    "j": "ʤ",
    "k": "k",
    "l": "l",
    "m": "m",
    "n": "n",
    "o": "ɑ",
    "p": "p",
    "q": "k",
    "r": "ɹ",
    "s": "s",
    "t": "t",
    "u": "ʌ",
    "v": "v",
    "w": "w",
    "x": "ks",
    "y": "j",
    "z": "z",
}
_LETTER_NAMES: dict[str, str] = {
    "a": "A",
    "b": "bi",
    "c": "si",
    "d": "di",
    "e": "i",
    "f": "ɛf",
    "g": "ʤi",
    "h": "Aʧ",
    "i": "I",
    "j": "ʤA",
    "k": "kA",
    "l": "ɛl",
    "m": "ɛm",
    "n": "ɛn",
    "o": "O",
    "p": "pi",
    "q": "kju",
    "r": "ɑɹ",
    "s": "ɛs",
    "t": "ti",
    "u": "ju",
    "v": "vi",
    "w": "dʌbəlju",
    "x": "ɛks",
    "y": "wI",
    "z": "zi",
}
_SUFFIX_IPA: tuple[tuple[str, str], ...] = (
    ("ing", "ɪŋ"),
    ("ly", "li"),
    ("ed", "d"),
    ("es", "z"),
    ("s", "z"),
)


def _int_to_words(number: int) -> str:
    if number < 0:
        return f"minus {_int_to_words(-number)}"
    if number < 20:
        return _ONES[number]
    if number < 100:
        tens, rem = divmod(number, 10)
        return _TENS[tens] if rem == 0 else f"{_TENS[tens]} {_ONES[rem]}"
    if number < 1000:
        hundreds, rem = divmod(number, 100)
        head = f"{_ONES[hundreds]} hundred"
        return head if rem == 0 else f"{head} {_int_to_words(rem)}"
    for scale, label in ((1_000_000_000, "billion"), (1_000_000, "million")):
        if number >= scale:
            major, rem = divmod(number, scale)
            head = f"{_int_to_words(major)} {label}"
            return head if rem == 0 else f"{head} {_int_to_words(rem)}"
    major, rem = divmod(number, 1_000)
    head = f"{_int_to_words(major)} thousand"
    return head if rem == 0 else f"{head} {_int_to_words(rem)}"


def _ordinal_words(number: int) -> str:
    words = _int_to_words(number).split()
    last = words[-1]
    if last in _ORDINAL_IRREGULAR:
        words[-1] = _ORDINAL_IRREGULAR[last]
    elif last.endswith("y"):
        words[-1] = f"{last[:-1]}ieth"
    else:
        words[-1] = f"{last}th"
    return " ".join(words)


def _replace_currency(match: re.Match[str]) -> str:
    dollars = int(match.group(1).replace(",", ""))
    cents_raw = match.group(2)
    unit = "dollar" if dollars == 1 else "dollars"
    spoken = f"{_int_to_words(dollars)} {unit}"
    if cents_raw:
        cents = int(cents_raw.ljust(2, "0"))
        if cents:
            cent_unit = "cent" if cents == 1 else "cents"
            return f"{spoken} and {_int_to_words(cents)} {cent_unit}"
    return spoken


def _replace_time(match: re.Match[str]) -> str:
    hour = int(match.group(1))
    minute = int(match.group(2))
    suffix = match.group(3)
    parts = [_int_to_words(hour)]
    if minute == 0 and not suffix:
        parts.append("o'clock")
    elif 0 < minute < 10:
        parts.extend(["oh", _int_to_words(minute)])
    elif minute >= 10:
        parts.append(_int_to_words(minute))
    if suffix:
        cleaned = suffix.lower().replace(".", "")
        parts.append("a m" if cleaned == "am" else "p m")
    return " ".join(parts)


def _replace_percent(match: re.Match[str]) -> str:
    raw = match.group(1).replace(",", "")
    if "." in raw:
        whole, frac = raw.split(".", 1)
        digits = " ".join(_ONES[int(ch)] for ch in frac)
        return f"{_int_to_words(int(whole))} point {digits} percent"
    return f"{_int_to_words(int(raw))} percent"


def _replace_decimal(match: re.Match[str]) -> str:
    whole = int(match.group(1).replace(",", ""))
    frac = " ".join(_ONES[int(ch)] for ch in match.group(2))
    return f"{_int_to_words(whole)} point {frac}"


def _replace_integer(match: re.Match[str]) -> str:
    raw = match.group(1).replace(",", "")
    if len(raw) > 12:
        return " ".join(_ONES[int(ch)] for ch in raw)
    num = int(raw)
    if 1900 <= num <= 2099 and len(raw) == 4:
        hi, lo = divmod(num, 100)
        if lo == 0:
            return f"{_int_to_words(hi)} hundred"
        if hi == 20 and lo < 10:
            return f"two thousand {_int_to_words(lo)}"
        if lo < 10:
            return f"{_int_to_words(hi)} oh {_int_to_words(lo)}"
        return f"{_int_to_words(hi)} {_int_to_words(lo)}"
    return _int_to_words(num)


def _normalize_text(text: str) -> str:
    out = text.replace("’", "'").replace("‘", "'").replace("&", " and ")
    for pattern, replacement in _ABBREVIATIONS:
        out = pattern.sub(replacement, out)
    out = _CURRENCY.sub(_replace_currency, out)
    out = _TIME.sub(_replace_time, out)
    out = _PERCENT.sub(_replace_percent, out)
    out = _ORDINAL.sub(lambda m: _ordinal_words(int(m.group(1))), out)
    out = _DECIMAL.sub(_replace_decimal, out)
    return _INTEGER.sub(_replace_integer, out)


def _lexicon_value(entry: Any) -> str | None:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        mapping = cast(dict[str, Any], entry)
        default = mapping.get("DEFAULT")
        if isinstance(default, str):
            return default
        for value in mapping.values():
            if isinstance(value, str):
                return value
    return None


def _fallback_ipa(word: str) -> str:
    if len(word) <= 4 and word.isupper():
        return " ".join(_LETTER_NAMES.get(ch, "") for ch in word.lower()).strip()
    lower = word.lower().replace("'", "")
    if lower.endswith("e") and len(lower) > 3 and lower[-2] not in "aeiou":
        lower = lower[:-1]
    out: list[str] = []
    idx = 0
    while idx < len(lower):
        matched = False
        for grapheme, ipa in _DIGRAPH_IPA:
            if lower.startswith(grapheme, idx):
                out.append(ipa)
                idx += len(grapheme)
                matched = True
                break
        if matched:
            continue
        out.append(_LETTER_IPA.get(lower[idx], ""))
        idx += 1
    return "".join(out)


def _find_split(window: list[int]) -> int:
    for idx in range(len(window) - 1, max(0, len(window) // 2), -1):
        if window[idx] in _SENTENCE_BREAK_IDS:
            return idx + 1
    for idx in range(len(window) - 1, max(0, len(window) // 3), -1):
        if window[idx] in _BREAK_IDS:
            return idx + 1
    return len(window)


class KokoroPhonemizer:
    """Converts English text into Kokoro's 114-symbol IPA string and bounded token chunks."""

    def __init__(self, gold: dict[str, Any], silver: dict[str, Any]) -> None:
        self._gold = gold
        self._silver = silver

    def _lookup(self, word: str) -> str | None:
        for table in (self._gold, self._silver):
            if word in table and (found := _lexicon_value(table[word])) is not None:
                return found
            low = word.lower()
            if low in table and (found := _lexicon_value(table[low])) is not None:
                return found
        return None

    def _word_to_ipa(self, word: str) -> str:
        if (direct := self._lookup(word)) is not None:
            return direct
        low = word.lower()
        if low.endswith("'s") and len(low) > 2:
            stem = self._lookup(low[:-2])
            if stem is not None:
                suffix = "s" if stem[-1:] in "ptkfθ" else "z"
                return f"{stem}{suffix}"
        for ending, ipa_suffix in _SUFFIX_IPA:
            if low.endswith(ending) and len(low) > len(ending) + 2:
                stem = self._lookup(low[: -len(ending)])
                if stem is not None:
                    return f"{stem}{ipa_suffix}"
        return _fallback_ipa(word)

    def phonemize(self, text: str) -> str:
        normalized = _normalize_text(text)
        parts: list[str] = []
        for match in _TOKEN.finditer(normalized):
            tok = match.group(0)
            if tok == "-":
                parts.append(" ")
            elif tok in KOKORO_VOCAB:
                if parts and parts[-1] == " ":
                    parts.pop()
                parts.append(tok)
                if tok in ";:,.!?—…":
                    parts.append(" ")
            else:
                ipa = self._word_to_ipa(tok)
                if ipa:
                    if parts and parts[-1] not in (" ", "(", '"', "“"):
                        parts.append(" ")
                    parts.append(ipa)
        return "".join(parts).strip()

    def tokenize_chunks(self, phonemes: str) -> list[list[int]]:
        """Map IPA string to Kokoro vocab IDs and split cleanly within `MAX_PHONEME_TOKENS`."""
        ids = [KOKORO_VOCAB[ch] for ch in phonemes if ch in KOKORO_VOCAB]
        if not ids:
            return []
        chunks: list[list[int]] = []
        start = 0
        while start < len(ids):
            if len(ids) - start <= MAX_PHONEME_TOKENS:
                chunk = ids[start:]
                if chunk:
                    chunks.append(chunk)
                break
            window = ids[start : start + MAX_PHONEME_TOKENS]
            split = _find_split(window)
            chunk = ids[start : start + split]
            if chunk:
                chunks.append(chunk)
            start += split
            while start < len(ids) and ids[start] == KOKORO_VOCAB[" "]:
                start += 1
        return chunks
