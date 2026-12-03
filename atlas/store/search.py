"""FTS5 search over messages: the rep's or the model's words made into a query that can't fail, and
snippets."""

import re
from dataclasses import dataclass

# Wrapped around each match by FTS5's snippet(): control characters no message carries.
MATCH_START = "\x02"
MATCH_END = "\x03"
_PHRASE_OR_WORD = re.compile(r'"([^"]*)"|([^\s"]+)')
_OPERATORS = ("AND", "OR", "NOT")


@dataclass(frozen=True)
class SnippetPart:
    """A run of a matching message's text; `match` when it is one of the searched words."""

    text: str
    match: bool


def match_words(query: str) -> str:
    """An FTS5 query for messages holding every word of the rep's query, as typed so far.

    Each word matches as a prefix ("acm" finds "Acme"), a quoted phrase as a phrase. Every term
    is a quoted FTS5 string, so nothing the rep types is read as query syntax and the query never
    fails. Empty when the query has no words.
    """
    terms: list[str] = []
    # SQLite reads a NUL as the end of the query, which would leave a quote open.
    for phrase, word in _PHRASE_OR_WORD.findall(query.replace("\x00", " ")):
        text: str = phrase or word
        if not re.search(r"\w", text):
            continue
        quoted = '"' + text.replace('"', '""') + '"'
        terms.append(quoted if phrase else quoted + "*")
    return " ".join(terms)


def match_expression(query: str, *, not_within: str | None = None) -> str:
    """An FTS5 query for the model's search: `match_words` between the operators it wrote.

    OR, NOT and AND in capitals join the words around them as in FTS5 (NOT binds tightest, then
    AND, then OR); the words between are read as `match_words` reads them, so the query never
    fails. An operator without words on both sides is dropped, and of two in a row the last
    counts. `not_within`, an FTS5 column filter, keeps the words after NOT to those columns, so
    NOT leaves out only rows holding them there. Empty when the query has no words.
    """
    expression = ""
    operator: str | None = None
    words: list[str] = []

    def take_words() -> None:
        nonlocal expression, operator
        terms = match_words(" ".join(words))
        words.clear()
        if terms:
            if operator == "NOT" and not_within:
                terms = f"{not_within} : ({terms})"
            joined = f" {operator or 'AND'} " if expression else ""
            expression += f"{joined}({terms})"
            operator = None

    for found in _PHRASE_OR_WORD.finditer(query):
        if found.group(2) in _OPERATORS:
            take_words()
            operator = found.group(2) if expression else None
        else:
            words.append(found.group(0))
    take_words()
    return expression


def snippet_parts(snippet: str) -> list[SnippetPart]:
    """A snippet marked with MATCH_START and MATCH_END, split into plain and matching runs."""
    pieces = re.split(f"{MATCH_START}|{MATCH_END}", snippet)
    # The markers alternate, so every odd piece is a match.
    return [SnippetPart(piece, index % 2 == 1) for index, piece in enumerate(pieces) if piece]
