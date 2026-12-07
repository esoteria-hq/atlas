"""FTS5 search over messages: the user's or the model's words made into a query that can't fail,
and snippets."""

import re
from dataclasses import dataclass

MATCH_START = "\x02"
MATCH_END = "\x03"
_PHRASE_OR_WORD = re.compile(r'"([^"]*)"|([^\s"]+)')
_OPERATORS = ("AND", "OR", "NOT")


@dataclass(frozen=True)
class SnippetPart:
    text: str
    match: bool


def match_words(query: str) -> str:
    """An FTS5 query for messages holding every word of the user's query, as typed so far: each
    word a prefix ("acm" finds "Acme"), a quoted phrase a phrase. It never fails; empty when the
    query has no words."""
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
    """An FTS5 query for the model's search: `match_words` between the OR, NOT and AND it wrote, so
    it never fails. `not_within`, an FTS5 column filter, keeps the words after NOT to those
    columns. Empty when the query has no words."""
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
    pieces = re.split(f"{MATCH_START}|{MATCH_END}", snippet)
    return [SnippetPart(piece, index % 2 == 1) for index, piece in enumerate(pieces) if piece]
