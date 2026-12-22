"""The facts a drawn picture states that its user never gave: a figure, a date or an address in its
words and not in theirs. A picture goes out as it is, so a month or a rate Atlas filled in by itself
is worse than a missing one (docs/adr/2026-12-22-every-model-draws-pictures-in-code.md)."""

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
_SPOKEN = {
    word: str(number)
    for number, words in enumerate(
        (
            "zero",
            "one once first",
            "two twice second half",
            "three third",
            "four fourth quarter",
            "five fifth",
            "six sixth",
            "seven seventh",
            "eight eighth",
            "nine ninth",
            "ten tenth",
            "eleven eleventh",
            "twelve twelfth dozen",
        )
    )
    for word in words.split()
}
_MOST = 12
_LONGEST = 90


def not_given(shown: Sequence[str], said: Iterable[str]) -> list[str]:
    """The lines of the picture's words (`shown`) with a figure, date or address that is nowhere in
    what the user `said`, in order. Numbers that only count the picture's own steps are no claim."""
    given: set[str] = set()
    for words in said:
        given |= _facts(words, typed=True) | {
            _SPOKEN[word] for word in re.findall(r"[a-z]+", words.lower()) if word in _SPOKEN
        }
    steps = _steps(shown)
    lines = (line for line in shown if line not in steps and _facts(line) - given)
    return [line[:_LONGEST] for line in dict.fromkeys(lines)][:_MOST]


def _facts(words: str, *, typed: bool = False) -> set[str]:
    """The facts in `words`, each written one way: 1,200 and 1200, Feb and February, are the same.
    In words the user `typed`, "sat" and "mar" are a day and a month however they stand."""
    found = {address.lower().rstrip(".") for address in _ADDRESS.findall(words)}
    rest = _ADDRESS.sub(" ", words)
    numbers = [match for match in _NUMBER.finditer(rest) if not _only_minutes(rest, match)]
    found |= {_plain(match.group()) for match in numbers}
    for month in _MONTH.finditer(rest):
        name = month.group(1).lower()
        # "may" and "mar" are words too: a month stands beside its day or year.
        near = rest[max(0, month.start() - 6) : month.end() + 6]
        if (
            typed
            or name not in {"may", "mar"}
            or re.search(r"\d", near)
            or len(month.group()) > len("Mar.")
        ):
            found.add(f"month {_MONTHS.index(name) + 1}")
    for day in _DAY.finditer(rest):
        name = day.group().lower().rstrip(".")
        # "sat", "sun" and "wed" are words too, unless written as a name.
        if typed or name.endswith(("day", "days")) or day.group()[0].isupper():
            found.add(f"day {day.group(1).lower()}")
    return found


def _only_minutes(words: str, number: re.Match[str]) -> bool:
    """The `00` of 7:00, which says no more than 7."""
    return number.start() > 0 and words[number.start() - 1] == ":" and not int(number.group()[:2])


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
