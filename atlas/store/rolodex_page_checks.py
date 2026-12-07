"""The checks the page writer (`rolodex_pages.write`) holds a page's own words to, below its top
block and outside its Touches."""

import re
import unicodedata
from collections.abc import Callable

from atlas.store import rolodex_touch_section as touch_section
from atlas.store.rolodex_top_block import split_page
from atlas.text_security import redact

UNCERTAINTIES_SHAPE = (
    "a line of its own, `Uncertainties: <what is unsure, and why>` (`Uncertainties: none` when"
    " every claim stands on its source), above the Touches section"
)
_UNCERTAINTIES = re.compile(
    r"^(?:[-*+][ \t]+)?(?:\*\*)?Uncertainties(?:\*\*)?:(?:\*\*)?[ \t]*\S", re.MULTILINE
)
QUOTE = re.compile(r"(?<!\w)[\"“”]([^\"“”\n]*\w[^\"“”\n]*)[\"“”](?!\w)")
CITED = re.compile(r"(?<![\w-])raw/[0-9]{4}/[0-9]{2}/[a-z0-9][a-z0-9._-]*\.md")
_CITATION = re.compile(r"(?<![\w-])raw/[0-9]{4}/[0-9]{2}/[a-z0-9][a-z0-9._-]*")
_CODE = re.compile(r"`[^`\n]*`")
_FENCE = re.compile(r"^\s*(```|~~~)")
_QUOTED_AT_LINE_START = re.compile(r"^[ \t]*(?:>[ \t]?)+", re.MULTILINE)
_SAME = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "‐": "-",
        "‑": "-",
        "–": "-",
        "—": "-",
        "…": "...",
    }
)
_EDGES = " \t.,;:!?'\"-"
_EMPHASIS = re.compile(r"\*+|(?<!\w)_+|_+(?!\w)")
_LEFT_OUT = re.compile(r"[\[(]\s*\.\.\.\s*[\])]")
_YOU_SAID = re.compile(r"(\*\*|__)\s*You said(?![A-Za-z])[^*_\n]*(\*\*|__)", re.IGNORECASE)
# A page never says "you" (docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md).
_TO_THE_USER = re.compile(r"\byou(?:r|rs|rself|'ve|'re|'d|'ll)?\b", re.IGNORECASE)
_TOP = re.compile(r"\A---\n(.*?)\n---", re.DOTALL)
_OF_A_GLANCE = re.compile(r"^where:\s*glance\b", re.MULTILINE | re.IGNORECASE)


SCRUBBED = "[REDACTED]"
_WORD = re.compile(r"\w+")
_BEFORE = re.compile(r"\S*\s*$")


def scrubbed_problem(path: str, text: str, before: str | None) -> str | None:
    """Why the file at `path` can't be written as `text`: it holds the scrub's mark more often than
    `before` did; None otherwise
    (docs/adr/2026-11-16-a-rolodex-write-never-stores-the-scrubs-mark.md)."""
    if text.count(SCRUBBED) <= (before or "").count(SCRUBBED):
        return None
    return (
        f"{path}: {SCRUBBED} stands where Atlas hid words from you that read like a credential,"
        " and writing it would put it over those words for good: change the file with action"
        f" edit, whose old and new leave the lines holding {SCRUBBED} out"
    )


def hidden_problem(path: str, text: str, before: str | None, users_word: str | None) -> str | None:
    """Why the file at `path` can't be written as `text`: it drops words the model saw only as the
    scrub's mark; None when every such word stays, or `users_word` names the line it drops."""
    if before is None:
        return None
    said = set(_WORD.findall((users_word or "").casefold()))
    for line in before.splitlines():
        shown = redact(line)
        if shown == line:
            continue
        hidden = _hidden(line, shown)
        if all(text.count(each) >= before.count(each) for each in hidden):
            continue
        named = set(_WORD.findall(shown.split(SCRUBBED, 1)[0].casefold()))
        if named and named <= said:
            continue
        return (
            f"{path}: the line “{shown.strip()}” holds words Atlas hid from you as"
            f" {SCRUBBED}, and this change leaves them out, so they would be lost for good: change"
            " the file with action edit, whose old and new leave that line out. It goes only on"
            " the user's own words naming it, given as users_word."
        )
    return None


def _hidden(line: str, shown: str) -> list[str]:
    parts = shown.split(SCRUBBED)
    found = re.fullmatch("(.+?)".join(re.escape(part) for part in parts), line, re.DOTALL)
    if found is None:
        return []
    return [
        (lead[0] if (lead := _BEFORE.search(part)) else "") + value
        for part, value in zip(parts, found.groups(), strict=False)
    ]


def words_of(text: str | None) -> str:
    """A page's own words: below its top block, without the Touches section code keeps."""
    if text is None:
        return ""
    _, body = split_page(text)
    words, _ = touch_section.split(body)
    return words


def uncertainties_problem(path: str, text: str, before: str | None) -> str | None:
    """Why the page at `path` can't be written as `text` for want of its Uncertainties line; None
    when it has one, or the change leaves the words of a page already kept as they were."""
    words = _own_words(path, text)
    if _UNCERTAINTIES.search("\n".join(_unfenced(words))):
        return None
    if before is not None and words.strip() == _own_words(path, before).strip():
        return None
    return f"{path}: every page carries its Uncertainties line: {UNCERTAINTIES_SHAPE}"


def quote_problems(
    path: str, text: str, before: str | None, note: Callable[[str], str | None]
) -> list[str]:
    """Why each quote the page at `path` adds can't be written: its words aren't in any source note
    its line cites, or none of those notes is in the Rolodex; `note` gives a note's text as the
    change leaves it. A quote on a line citing no note is not checked."""
    held = set(_quotes(_own_words(path, before)))
    problems: list[str] = []
    for quoted, cited in _quotes(_own_words(path, text)):
        if (quoted, cited) in held or not cited:
            continue
        notes = {each: note(each) for each in cited}
        if any(said is not None and _found(quoted, said) for said in notes.values()):
            continue
        shown = " ".join(quoted.split())
        if all(said is None for said in notes.values()):
            problems.append(
                f'{path}: the quote "{shown}" cites {", ".join(cited)}, which isn\'t in the'
                " Rolodex: write that source note in the same change, with the words it quotes"
            )
        else:
            problems.append(
                f'{path}: the quote "{shown}" isn\'t in {", ".join(cited)}, the source note its'
                " line cites: quote the note's exact words (… for words left out), or say it"
                " without quote marks"
            )
    return problems


def glance_problems(
    path: str, text: str, before: str | None, note: Callable[[str], str | None]
) -> list[str]:
    """Why each line the page at `path` adds marking the user's word (**You said**) can't be
    written: it cites a Glance's source note, never the user's word
    (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md)."""
    held = set(words_of(before).splitlines())
    problems: list[str] = []
    for line in words_of(text).splitlines():
        if line in held or not _YOU_SAID.search(line):
            continue
        glanced = [each for each in CITED.findall(_CODE.sub("", line)) if _of_a_glance(note(each))]
        if glanced:
            problems.append(
                f"{path}: {', '.join(glanced)} is a Glance, what the user saw on their Mac, never"
                " the user's word: write what it shows as seen there and when, without **You said**"
            )
    return problems


def _own_words(path: str, text: str | None) -> str:
    if touch_section.has_touches(path) or text is None:
        return words_of(text)
    return split_page(text)[1]


def unmarked_problem(path: str, text: str, before: str | None) -> str | None:
    """Why a change on the user's word (`users_word`) can't write the page at `path` as `text`: it
    adds words to a page kept already and no line it adds marks them **You said**. None when it adds
    no words, marks them, or makes the page."""
    if before is None:
        return None
    held = set(words_of(before).splitlines())
    added = [line for line in words_of(text).splitlines() if line.strip() and line not in held]
    if not added or any(_YOU_SAID.search(line) for line in added):
        return None
    return (
        f"{path}: this change is the user's word, so mark what they said on the line it adds:"
        " `**You said** (16 Nov): …`, with the day they said it; a reading writes over a line"
        " without that mark."
    )


def addressed_problem(why: object) -> str | None:
    """Why Left out's `why` can't be stored as written: it speaks to the user as "you". Quoted words
    stay."""
    if not isinstance(why, str) or not _TO_THE_USER.search(QUOTE.sub("", why)):
        return None
    return (
        f'left_out.why "{why}" speaks to the user: a page is stored about "the user" ("the user'
        ' asked not to email her again"), and the app shows it to them as "you".'
    )


def _of_a_glance(said: str | None) -> bool:
    top = _TOP.match(said or "")
    return top is not None and _OF_A_GLANCE.search(top.group(1)) is not None


def _quotes(words: str) -> list[tuple[str, tuple[str, ...]]]:
    found: list[tuple[str, tuple[str, ...]]] = []
    for line in _unfenced(words):
        cited = tuple(dict.fromkeys(_note_path(each) for each in _CITATION.findall(line)))
        found += [(quoted, cited) for quoted in QUOTE.findall(_CODE.sub("", line))]
    return found


def _unfenced(words: str) -> list[str]:
    kept: list[str] = []
    fenced = False
    for line in words.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            kept.append(line)
    return kept


def _note_path(cited: str) -> str:
    return cited.rstrip(".").removesuffix(".md") + ".md"


def _found(quoted: str, said: str) -> bool:
    within = _same(_QUOTED_AT_LINE_START.sub("", said))
    at = 0
    for each in _LEFT_OUT.sub("...", _same(quoted)).split("..."):
        part = each.strip(_EDGES)
        if not part:
            continue
        match = re.compile(r"(?<!\w)" + re.escape(part) + r"(?!\w)").search(within, at)
        if match is None:
            return False
        at = match.end()
    return True


def _same(words: str) -> str:
    plain = _EMPHASIS.sub("", unicodedata.normalize("NFKC", words).translate(_SAME))
    return " ".join(plain.split()).casefold()
