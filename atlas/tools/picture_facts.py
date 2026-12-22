"""The facts a drawn picture states that its user never gave: a figure, a date or an address in its
words and not in theirs. A picture goes out as it is, so a month or a rate Atlas filled in by itself
is worse than a missing one (docs/adr/2026-12-22-every-model-draws-pictures-in-code.md). The
picture's words are read strictly and the user's generously, in every way they might be meant: to
be told that Atlas made up what they typed is worse still."""

import re
from collections.abc import Iterable, Sequence

_NUMBER = re.compile(r"(?<![A-Za-z\d])\d+(?:[.,]\d+)*")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?:uary|ruary|ch|il|e|y|ust|t|tember|ober"
    r"|ember)?\b\.?",
    re.IGNORECASE,
)
_DAY = re.compile(r"\b(mon|tue|wed|thu|fri|sat|sun)(?:s|nes|rs|ur)?(?:day)?s?\b\.?", re.IGNORECASE)
_ADDRESS = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+|(?:https?://|www\.)\S+"
    r"|\b[\w-]+\.(?:com|org|net|io|co|ai|app|dev|shop|store|uk|de|fr|es|it|nl|eu|us|ca|au|in)\b",
    re.IGNORECASE,
)
# A time with its minutes: 5:30, 17:30, 5.30pm. 5.30 alone is a price.
_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2})|[.](\d{2})(?=\s?[ap]\.?m))", re.IGNORECASE)
# A date as people type one: 14/3, 14.3.2027, 2027-03-14.
_SLASHED = re.compile(r"\b\d{1,4}([/.-])\d{1,2}(?:\1\d{1,4})?\b")
# A phone number, which each person spaces their own way.
_PHONE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
_UNITS = [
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
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_COUNTS = {
    **{word: number for number, word in enumerate(_UNITS)},
    **{word: 10 * number for number, word in enumerate(_TENS, 2)},
}
_ORDINALS = {
    **{word: number for number, word in enumerate(["first", "second", "third"], 1)},
    **{"fifth": 5, "eighth": 8, "ninth": 9, "twelfth": 12, "once": 1, "twice": 2, "dozen": 12},
    **{f"{word}th": number for number, word in enumerate(_UNITS) if number > 3},
    **{f"{word[:-1]}ieth": 10 * number for number, word in enumerate(_TENS, 2)},
}
# What a word can come to in a picture: half price is 50%, half past five 5:30.
_MEANT = {
    "half": {"50", "30", "0.5", "2"},
    "quarter": {"25", "15", "45", "0.25", "4"},
    "noon": {"12"},
    "midday": {"12"},
    "midnight": {"12", "0"},
}
_MOST = 12
_LONGEST = 90


def not_given(
    shown: Sequence[str], said: Iterable[str], *, listed: Sequence[str] = ()
) -> list[str]:
    """The lines of the picture's words (`shown`) with a figure, date or address that is nowhere in
    what the user `said`, and those `listed` before that still show, in order. Numbers that only
    count the picture's own steps are no claim."""
    typed = list(said)
    given = {fact for words in typed for fact in _facts(words) | _meant(words)}
    digits = " ".join(re.sub(r"\D", "", words) for words in typed)
    steps = _steps(shown)
    lines = (
        line
        for line in shown
        if line[:_LONGEST] in listed
        or (line not in steps and _facts(_without_phones(line, digits)) - given)
    )
    return [line[:_LONGEST] for line in dict.fromkeys(lines)][:_MOST]


def _facts(words: str) -> set[str]:
    """The facts in `words`, each written one way: 1,200 and 1200, 5:30pm and 17:30, Feb and
    February, are the same."""
    found = {address.lower().rstrip(".") for address in _ADDRESS.findall(words)}
    rest = _ADDRESS.sub(" ", words)
    for hour, colon, dot in _TIME.findall(rest):
        found |= {_hour(hour)} | {str(int(minutes)) for minutes in (colon or dot,) if int(minutes)}
    rest = _TIME.sub(" ", rest)
    found |= {_plain(number) for number in _NUMBER.findall(rest)}
    for month in _MONTH.finditer(rest):
        name = month.group(1).lower()
        # "may" and "mar" are words too: a month stands beside its day or year.
        near = rest[max(0, month.start() - 6) : month.end() + 6]
        whole = name not in {"may", "mar"} or len(month.group()) > len("Mar.")
        if whole or re.search(r"\d", near):
            found.add(f"month {_MONTHS.index(name) + 1}")
    for day in _DAY.finditer(rest):
        # "sat", "sun" and "wed" are words too, unless written as a name.
        if day.group().lower().rstrip(".").endswith(("day", "days")) or day.group()[0].isupper():
            found.add(f"day {day.group(1).lower()}")
    return found


def _meant(words: str) -> set[str]:
    """What the user's words may come to besides what they say outright."""
    found = {f"month {_MONTHS.index(name.lower()) + 1}" for name in _MONTH.findall(words)}
    found |= {f"day {name.lower()}" for name in _DAY.findall(words)}
    for date in _SLASHED.finditer(words):
        numbers = [int(number) for number in re.findall(r"\d+", date.group())]
        found |= {str(number) for number in numbers}
        found |= {f"month {number}" for number in numbers if 1 <= number <= 12}
    # 5pm may be shown as 17:00, and 5.30 with no pm as a time.
    for hour, minutes in re.findall(r"\b(\d{1,2})(?:[.:](\d{2}))?\b", words):
        found |= {_hour(hour)} | ({str(int(minutes))} if minutes else set())
    spoken = re.findall(r"[a-z]+", words.lower())
    for word in spoken:
        found |= _MEANT.get(word, set())
    return found | _counted(spoken)


def _counted(spoken: Sequence[str]) -> set[str]:
    """The numbers written out in the user's words: twenty, twenty five, two hundred, tenth."""
    found: set[str] = set()
    total = 0
    going = False
    for word in [*spoken, ""]:
        value = _COUNTS.get(word, _ORDINALS.get(word))
        if value is not None:
            found.add(str(value))
            total, going = total + value, True
        elif going and word in {"hundred", "thousand", "million"}:
            total = max(total, 1) * {"hundred": 100, "thousand": 1_000, "million": 1_000_000}[word]
        elif word != "and" or not going:
            if going:
                found.add(str(total))
            total, going = 0, False
    return found


def _hour(hour: str) -> str:
    """An hour on a twelve hour clock, so 17:30 is 5:30pm."""
    return str((int(hour) - 1) % 12 + 1) if 0 < int(hour) <= 24 else str(int(hour))


def _without_phones(line: str, digits: str) -> str:
    """The line less any phone number the user gave, however it is spaced."""

    def left(phone: re.Match[str]) -> str:
        number = re.sub(r"\D", "", phone.group())
        return " " if len(number) >= 6 and number in digits else phone.group()

    return _PHONE.sub(left, line)


def _plain(number: str) -> str:
    grouped = re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", number)
    plain = number.replace(",", "") if grouped else number.replace(",", ".")
    whole, _, part = plain.partition(".")
    part = part.rstrip("0")
    return f"{int(whole)}.{part}" if part else str(int(whole))


def _steps(shown: Sequence[str]) -> set[str]:
    """The lines that only count, such as steps or the marks of a ruler or a timeline: a bare
    number each, where the picture's numbers run from 1 with none missing up to the last of them."""
    counted = {
        line: int(match.group(1))
        for line in shown
        if (match := re.fullmatch(r"(?:step\s+)?(\d{1,2})[.)]?", line.strip(), re.IGNORECASE))
    }
    every = {int(number) for line in shown for number in re.findall(r"\b\d{1,2}\b", line)}
    numbers = set(counted.values())
    runs = len(numbers) > 1 and every >= set(range(1, max(numbers) + 1))
    return set(counted) if runs else set()
