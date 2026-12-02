"""What an undo of a Rolodex change counts as a later change to a file: any difference but in what
code alone keeps on a page, its top block's `overview` (rewritten from the page's words when the
app opens it, `api/rolodex_overviews.py`) and its Touches section (rewritten from the envelopes,
`rolodex_touches`), so code's own upkeep of a page never stands between the user and an undo
(GLOSSARY.md, History). index.md is shared, each of its lines a page's (`index_lines`): an undo
puts back or takes out only the lines of the pages its changes changed there, and a later line
of another page is no change to it. Pure: no files, no git."""

from collections.abc import Collection, Sequence

from atlas.store import rolodex_touch_section as touch_section
from atlas.store.rolodex_index_lines import index_lines
from atlas.store.rolodex_top_block import TopBlockProblem, is_page_path, parse_top_block, split_page


def changed_by_others(path: str, left: Sequence[str | None], found: Sequence[str | None]) -> bool:
    """Whether anything but the changes an undo puts back changed the file at `path` since the
    first of them: `left` is its text as each of them left it, oldest first, and `found` its text
    as the next of them found it, the last being the file as it stands (None where there is no
    file). A difference only in what code alone keeps on a page is no change."""
    return any(_own_part(path, a) != _own_part(path, b) for a, b in zip(left, found, strict=True))


def index_entries(was: Sequence[str | None], left: Sequence[str | None]) -> frozenset[str | None]:
    """The pages whose index.md lines the changes an undo puts back changed: `was` is index.md
    as each of them found it and `left` as each left it, oldest first; None among them when a
    change changed a line that is no page's (a heading, a note)."""
    return frozenset(
        page
        for a, b in zip(was, left, strict=True)
        for page in {p for _, p in index_lines(a or "")} | {p for _, p in index_lines(b or "")}
        if _lines_of(a, {page}) != _lines_of(b, {page})
    )


def index_changed_by_others(
    entries: frozenset[str | None], left: Sequence[str | None], found: Sequence[str | None]
) -> bool:
    """`changed_by_others` for index.md: whether a line of `entries` changed since the changes
    an undo puts back; any line at all when one of them changed a line that is no page's."""
    if None in entries:
        return any(a != b for a, b in zip(left, found, strict=True))
    pairs = zip(left, found, strict=True)
    return any(_lines_of(a, entries) != _lines_of(b, entries) for a, b in pairs)


def index_put_back(now: str, before: str, entries: frozenset[str | None]) -> str:
    """index.md as it stands, with the lines of `entries` as they were `before` the changes an
    undo puts back, each after the line it followed then; all of `before` when one of them
    changed a line that is no page's."""
    if None in entries:
        return before
    result = [line for line, page in index_lines(now) if page not in entries]
    at = 0
    for line, page in index_lines(before):
        if page in entries:
            result.insert(at, line)
            at += 1
        elif line in result[at:]:
            at = result.index(line, at) + 1
    return "".join(result)


def _lines_of(text: str | None, pages: Collection[str | None]) -> list[str]:
    return [line for line, page in index_lines(text or "") if page in pages]


def _own_part(path: str, text: str | None) -> object:
    if text is None or not is_page_path(path):
        return text
    raw, body = split_page(text)
    # Code joins the Touches section a blank line below the words, whatever they ended with.
    words = (touch_section.split(body)[0] if touch_section.has_touches(path) else body).rstrip()
    try:
        fields = parse_top_block(text, path).fields
    except TopBlockProblem:
        return raw, words
    return {key: value for key, value in fields.items() if key != "overview"}, words
