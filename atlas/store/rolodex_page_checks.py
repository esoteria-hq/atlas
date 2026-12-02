"""The checks the page writer (`rolodex_pages.write`) holds a page's own words to, below its top
block and outside its Touches: its Uncertainties line, every quote it adds found in the source
note its line cites, and no line it adds giving a Glance as the user's word
(.scratch/atlas-memory/spec.md, The Rolodex; RULES.md, A page and Glances); and no file it
writes holding the scrub's mark more often than it did, or without words the scrub hid from the
model (docs/adr/2026-11-16-a-rolodex-write-never-stores-the-scrubs-mark.md)."""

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
# The line, bold or not, and as an item of a list too.
_UNCERTAINTIES = re.compile(
    r"^(?:[-*+][ \t]+)?(?:\*\*)?Uncertainties(?:\*\*)?:(?:\*\*)?[ \t]*\S", re.MULTILINE
)
# A quote: words between straight or curly double quotes on one line; a mark against a word, an
# inch mark (`27"`), opens or closes none.
QUOTE = re.compile(r"(?<!\w)[\"“”]([^\"“”\n]*\w[^\"“”\n]*)[\"“”](?!\w)")
# A source note a line cites, as a markdown link or a path alone (`../raw/…`, `raw/…`).
CITED = re.compile(r"(?<![\w-])raw/[0-9]{4}/[0-9]{2}/[a-z0-9][a-z0-9._-]*\.md")
# A source note a quote's line cites, however it names it: a link, a path alone or in code, with or
# without `.md` (`[[raw/…]]`).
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
# Bold or italic marks, which say how words looked, not what they were: `*` anywhere, `_` at a
# word's edge (`_italic_`, `__bold__`, never `john_doe`).
_EMPHASIS = re.compile(r"\*+|(?<!\w)_+|_+(?!\w)")
# Words left out within brackets: `[…]`, `[...]`, `(...)`.
_LEFT_OUT = re.compile(r"[\[(]\s*\.\.\.\s*[\])]")
# The user's word on a page (RULES.md, The user's word), as a model writes it: `**You said**`,
# `**You said:**`, `**You said (5 Nov)**:`, `__You said__`; and a source note's top block saying
# it is of a Glance (`where: glance <id>`).
_YOU_SAID = re.compile(r"(\*\*|__)\s*You said(?![A-Za-z])[^*_\n]*(\*\*|__)", re.IGNORECASE)
# Words addressed to the user, which a page never stores: it is about "the user", shown to them as
# "you" (docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md).
_TO_THE_USER = re.compile(r"\byou(?:r|rs|rself|'ve|'re|'d|'ll)?\b", re.IGNORECASE)
_TOP = re.compile(r"\A---\n(.*?)\n---", re.DOTALL)
_OF_A_GLANCE = re.compile(r"^where:\s*glance\b", re.MULTILINE | re.IGNORECASE)


# What `text_security.redact` puts where words read like a credential in every text the model is
# sent, a Rolodex file it read among them.
SCRUBBED = "[REDACTED]"
_WORD = re.compile(r"\w+")
# The last word of what a line shows before a mark, with what follows it (`authorization: `).
_BEFORE = re.compile(r"\S*\s*$")


def scrubbed_problem(path: str, text: str, before: str | None) -> str | None:
    """Why the file at `path` can't be written as `text` (it was `before`): it holds the scrub's
    mark more often than it did, so it would store words hidden from the model as hidden for
    good; None otherwise."""
    if text.count(SCRUBBED) <= (before or "").count(SCRUBBED):
        return None
    return (
        f"{path}: {SCRUBBED} stands where Atlas hid words from you that read like a credential,"
        " and writing it would put it over those words for good: change the file with action"
        f" edit, whose old and new leave the lines holding {SCRUBBED} out"
    )


def hidden_problem(path: str, text: str, before: str | None, users_word: str | None) -> str | None:
    """Why the file at `path` can't be written as `text` (it was `before`): it leaves out words a
    line held that the model was handed as the scrub's mark, which it never saw, so a rewrite
    from its read would lose them for good; None when every such word stays, or the user's own
    words (`users_word`) name the line it drops (its words before the mark)."""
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
    """What the scrub hid in `line`, as it reads `shown`: each hidden part with the word before
    it (`authorization: $50k`), so a word that is common alone counts only where it was hidden;
    none for a line that held the mark itself."""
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
    """Why the page at `path` can't be written as `text` (it was `before`) for want of its
    Uncertainties line; None when it has one, or when the change leaves the words of a page
    already kept as they were (a page from before the rule takes code's changes to its top block
    and Touches, and needs the line once its words change)."""
    words = _own_words(path, text)
    if _UNCERTAINTIES.search("\n".join(_unfenced(words))):
        return None
    if before is not None and words.strip() == _own_words(path, before).strip():
        return None
    return f"{path}: every page carries its Uncertainties line: {UNCERTAINTIES_SHAPE}"


def quote_problems(
    path: str, text: str, before: str | None, note: Callable[[str], str | None]
) -> list[str]:
    """Why each quote the page at `path` adds (one it didn't hold as `before`) can't be written:
    its words aren't in any source note its line cites, or none of those notes is in the Rolodex.
    `note` is a note's text as the change leaves it. A quote's words are found as written, with
    case, runs of spaces and line breaks, curly or straight quote marks and dashes, bold and
    italic marks, a note's `>` quote markers and the punctuation at either end aside; `...` or
    `…`, bare or in brackets, stands for words left out, the parts found in order. A quote on a
    line citing no note is not checked."""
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
    written: it cites the source note of a Glance, which is what the user saw on their Mac,
    never their word (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md)."""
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
    """`words_of` a person page; all of any other page below its top block, which keeps no
    Touches section."""
    if touch_section.has_touches(path) or text is None:
        return words_of(text)
    return split_page(text)[1]


def unmarked_problem(path: str, text: str, before: str | None) -> str | None:
    """Why a change the user's word makes (`users_word`) can't write the page at `path` as `text`
    (it was `before`): it adds words to a page kept already, and no line it adds marks them
    **You said**, the mark that keeps a later reading from writing over them (RULES.md, The
    user's word). None when it adds no words (Left out or labels alone), marks them, or makes
    the page (bringing back someone the user said to forget, at their word, writes what the
    sources say)."""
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
    """Why Left out's `why` can't be stored as written: it speaks to the user ("you asked"),
    where a page is about "the user", whom the app shows it to as "you", and every later run
    would read "you" as itself. Quoted words are someone's own and stay."""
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
    """Each quote in a page's words with the source notes its line cites, fenced code aside."""
    found: list[tuple[str, tuple[str, ...]]] = []
    for line in _unfenced(words):
        cited = tuple(dict.fromkeys(_note_path(each) for each in _CITATION.findall(line)))
        found += [(quoted, cited) for quoted in QUOTE.findall(_CODE.sub("", line))]
    return found


def _unfenced(words: str) -> list[str]:
    """The lines of `words` outside fenced code."""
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
    """Whether every part of `quoted` (split where it left words out) is in `said`, in order,
    each as whole words."""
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
    """Words as a quote and its note are compared: one form of each mark, one space, any case."""
    plain = _EMPHASIS.sub("", unicodedata.normalize("NFKC", words).translate(_SAME))
    return " ".join(plain.split()).casefold()
