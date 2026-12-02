"""What a file document says about itself, for its card (.scratch/home-today-output/issues/04):
the title inside it (a Markdown file's first heading, a web page's `<title>`, an Office file's own
title) and its first sentence, read from its first bytes. A kept file never changes but a Doc's,
whose digest then changes, so each is read once."""

import html
import io
import re
import sqlite3
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from atlas.integrations.mail_text import html_to_text
from atlas.store import published_files
from atlas.store.briefs import plain

# How much of a text file is read for its title and first sentence.
_HEAD_BYTES = 16_384
# The largest Office file opened for its own title.
_MOST_OFFICE_BYTES = 8 * 1_048_576
# The longest line a card shows; the card clamps it further.
MOST_LINE = 180
# A stop that may end a sentence: one with a space or the line's end after it.
_STOP = re.compile(r"[.!?](?=\s|$)")
# Words a full stop ends without ending the sentence ("Mr. Patel", "Acme Inc. signed").
_TITLES = {"mr", "mrs", "ms", "mx", "dr", "prof", "st", "jr", "sr", "vs", "etc", "inc", "ltd"}
_OPEN_OFFICE = {".docx", ".xlsx", ".pptx"}
_MARKDOWN = {".md", ".markdown"}
_WEB_PAGES = {".html", ".htm"}
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
# A line that is only a greeting: "Hi Priya,", "Hello team!", "Good morning".
_GREETING = re.compile(
    r"^(hi|hello|hey|dear|greetings|good (morning|afternoon|evening))\b[^.?]{0,40}[,!:]?$",
    re.IGNORECASE,
)
# A line that is no sentence: a table row, a fence, a rule, a picture or a comment.
_NOT_WORDS = re.compile(r"^(\||```|~~~|-{3,}|\*{3,}|_{3,}|!\[|<!--)")
# Fewer words than this is a label ("Points table"), not a sentence.
_FEWEST_WORDS = 4
_CORE_TITLE = "{http://purl.org/dc/elements/1.1/}title"


@dataclass(frozen=True)
class FileWords:
    # The title inside the file; empty when it names none.
    title: str = ""
    # Its first sentence, headings and greetings skipped; empty when it has none.
    sentence: str = ""


_READ: dict[tuple[str, str], FileWords] = {}
_MOST_REMEMBERED = 2_000


def of_file(database: sqlite3.Connection, file: published_files.PublishedFile) -> FileWords:
    key = (file.id, file.digest)
    found = _READ.get(key)
    if found is None:
        if len(_READ) >= _MOST_REMEMBERED:
            _READ.clear()
        found = _READ[key] = _read(database, file)
    return found


def is_page(file: published_files.PublishedFile) -> bool:
    """A web page or a Canvas: a page the reader draws rather than words, with its own icon."""
    return file.kind == "canvas" or Path(file.name).suffix.lower() in _WEB_PAGES


def _read(database: sqlite3.Connection, file: published_files.PublishedFile) -> FileWords:
    suffix = Path(file.name).suffix.lower()
    try:
        if suffix in _OPEN_OFFICE:
            return FileWords(title=_office_title(database, file))
        if suffix not in {*_MARKDOWN, *_WEB_PAGES, ".txt"}:
            return FileWords()
        head = published_files.read(database, file.id, 0, _HEAD_BYTES)[0]
    except (ValueError, OSError, zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        return FileWords()
    words = head.decode("utf-8", errors="ignore")
    if suffix in _WEB_PAGES:
        found = _TITLE.search(words)
        title = _one_line(html.unescape(found.group(1))) if found else ""
        return FileWords(title, _first_sentence(html_to_text(words).splitlines(), title))
    lines = words.splitlines()
    title = _first_heading(lines) if suffix in _MARKDOWN else ""
    return FileWords(title, _first_sentence(lines, title))


def _first_heading(lines: list[str]) -> str:
    """The words of the first Markdown heading in `lines`; empty for none."""
    return next(
        (
            words
            for line in lines
            if (found := _HEADING.match(line)) and (words := plain(found.group(1)))
        ),
        "",
    )


def _office_title(database: sqlite3.Connection, file: published_files.PublishedFile) -> str:
    """An Office file's own title (its core properties), when it is small enough to open."""
    if file.size > _MOST_OFFICE_BYTES:
        return ""
    with zipfile.ZipFile(io.BytesIO(published_files.whole(database, file))) as office:
        if "docProps/core.xml" not in office.namelist():
            return ""
        core = ElementTree.fromstring(office.read("docProps/core.xml"))
    found = core.find(_CORE_TITLE)
    return _one_line(found.text or "") if found is not None else ""


def _first_sentence(lines: list[str], title: str) -> str:
    """The first sentence of the first line that is words: never a heading, a greeting, the
    title again or a label."""
    for line in lines:
        stripped = line.strip()
        if not stripped or _HEADING.match(stripped) or _NOT_WORDS.match(stripped):
            continue
        words = plain(stripped)
        if not words or words == title or _GREETING.match(words):
            continue
        if len(words.split()) < _FEWEST_WORDS:
            continue
        return words[: next(_sentence_ends(words), len(words))]
    return ""


def _one_line(words: str) -> str:
    return " ".join(words.split())


def _sentence_ends(words: str) -> Iterator[int]:
    """Where each sentence in `words` ends, in order: after a stop with a space or the line's end
    after it, but not the full stop of a title or abbreviation ("Mr.", "e.g.", "U.S.") or an
    initial ("J. Smith")."""
    for stop in _STOP.finditer(words):
        before = words[: stop.start()].split()
        word = before[-1].lower() if before else ""
        if stop.group() == "." and (
            word in _TITLES or "." in word or (len(word) == 1 and word.isalpha())
        ):
            continue
        yield stop.end()


def card_line(words: str) -> str:
    """`words` as the line under a document card's heading: whole when they fit, else up to the
    last sentence's end that fits, else up to the last whole word that fits with "…"; never cut
    mid-word."""
    words = _one_line(words)
    if len(words) <= MOST_LINE:
        return words
    ends = [end for end in _sentence_ends(words) if end <= MOST_LINE]
    if ends and len(words[: ends[-1]].split()) >= _FEWEST_WORDS:
        return words[: ends[-1]]
    # Room for the "…"; the word the cut falls inside is left out whole.
    cut = words[: MOST_LINE - 1]
    if not words[MOST_LINE - 1].isspace() and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-–—") + "…"
